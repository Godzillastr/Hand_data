"""Prepare one explicitly selected recording for existing RM65/Gaia planning."""
import argparse
import json
from pathlib import Path
import time

import numpy as np

from modules.common.paths import OUTPUT_ROOT
from modules.mocap.geometry import quaternion_matrix
from modules.retargeting.fzmotion_hand import UNIT_SCALE, load_hand_session, sha256
from modules.retargeting.fzmotion_gaia import sample_indices, retarget_recording


def interval_indices(times, fps, start, end):
    times=np.asarray(times)
    if not np.isfinite([start,end]).all() or not times[0] <= start < end <= times[-1]:
        raise ValueError('选段必须在原录制时间范围内，且 start < end')
    indices=sample_indices(times,fps)
    sampled=times[indices]
    lo=max(0,int(np.searchsorted(sampled,start,side='right'))-1)
    hi=min(len(indices),int(np.searchsorted(sampled,end,side='left'))+1)
    return indices[lo:hi]


def relative_wrist(frame, hand_name, rigid_name, unit):
    if unit not in UNIT_SCALE:
        raise ValueError('需要明确的 mm/cm/m 单位')
    hands=[h for h in frame.get('custom_skeletons',()) if h.get('name')==hand_name and h.get('type')==1]
    bodies=[b for b in frame.get('rigid_bodies',()) if b.get('name')==rigid_name]
    if (len(hands)!=1 or not hands[0].get('is_tracked',True)
            or len(bodies)!=1 or not bodies[0].get('is_tracked')):
        raise ValueError('需要唯一的右手和已跟踪的参考刚体')
    roots=[b for b in hands[0]['bones'] if b['id']==0 and b.get('name')=='RightHand']
    if (len(roots)!=1 or not np.isfinite(roots[0].get('confidence',0))
            or roots[0].get('confidence',0)<=0):
        raise ValueError('手腕根节点缺失或置信度无效')
    root,body=roots[0],bodies[0]
    hp=np.array([root[k] for k in 'xyz'],dtype=float)
    op=np.array([body[k] for k in 'xyz'],dtype=float)
    hr=quaternion_matrix([root[k] for k in ('qx','qy','qz','qw')])
    objr=quaternion_matrix([body[k] for k in ('qx','qy','qz','qw')])
    if not np.isfinite([hp,op]).all() or hr is None or objr is None:
        raise ValueError('手腕或刚体位姿无效')
    markers=sorted(m['id'] for m in frame.get('markers',())
                   if m.get('name','').startswith(rigid_name+'Marker'))
    if len(markers)!=3 or len(set(markers))!=3:
        raise ValueError('参考刚体需要恰好三个具名标记点')
    return dict(position_mm=objr.T@(hp-op)*UNIT_SCALE[unit]*1000,
                rotation_object_hand=objr.T@hr,rigid_id=body['id'],marker_ids=markers)


def collect_relative_wrist(source, hand_name, rigid_name, unit, indices):
    positions=[];rotations=[];valid=[];identities=set();marker_sets=set()
    first,last=int(indices[0]),int(indices[-1])
    with Path(source).open() as stream:
        for i,line in enumerate(stream):
            try:
                result=relative_wrist(json.loads(line)['data'],hand_name,rigid_name,unit)
                positions.append(result['position_mm']);rotations.append(result['rotation_object_hand']);valid.append(True)
                if first<=i<=last:
                    identities.add(result['rigid_id']);marker_sets.add(tuple(result['marker_ids']))
            except (ValueError,KeyError,TypeError) as error:
                if first<=i<=last:
                    raise ValueError(f'选段源帧 {i} 相对手腕无效：{error}') from error
                positions.append(np.full(3,np.nan));rotations.append(np.full((3,3),np.nan));valid.append(False)
    if len(identities)!=1 or len(marker_sets)!=1:
        raise ValueError('所选区间的刚体 ID 或标记点集合发生变化')
    return dict(positions=positions,rotations=rotations,valid=valid,
                rigid_id=identities.pop(),marker_ids=list(marker_sets.pop()))


def prepare(session, output, *, start, end, unit, hand_name, rigid_name, fps=100.):
    session=Path(session).expanduser().resolve();output=Path(output).expanduser().resolve()
    if output.exists() or output.is_relative_to(session):
        raise ValueError('请选择原始会话之外尚不存在的输出目录')
    print('读取原录制，验证右手骨架…',flush=True)
    recording=load_hand_session(session,unit,hand_name,'local')
    indices=interval_indices(recording['times'],fps,start,end)
    if not recording['valid'][indices].all():
        reasons=recording['statuses'][indices[~recording['valid'][indices]]]
        raise ValueError(f'区间及两侧采样点包含无效手型：{dict(zip(*np.unique(reasons,return_counts=True)))}')
    wrist_data=collect_relative_wrist(recording['source'],hand_name,rigid_name,unit,indices)
    output.mkdir(parents=True)
    wrist=output/'relative_wrist.npz'
    np.savez_compressed(wrist,time_s=recording['times'],position_mm=np.asarray(wrist_data['positions']),
        rotation_object_hand=np.asarray(wrist_data['rotations']),valid=np.asarray(wrist_data['valid']),
        frame_numbers=recording['frame_numbers'],receipt_monotonic_ns=recording['receipt_monotonic_ns'])
    last=[0.]
    def progress(done,total):
        now=time.monotonic()
        if now-last[0]>=3 or done==total:
            print(f'选段 AKO {done}/{total}',flush=True);last[0]=now
    result=retarget_recording(recording,output/'hand',fps=fps,smooth=1.,
                              source_indices=indices,progress=progress)
    if not result['valid'].all():
        raise ValueError(f'AKO 仅 {result["valid"].sum()}/{len(indices)} 帧有效，未生成可供实机规划选择的清单')
    manifest=dict(schema_version=1,session=str(session),source=str(recording['source']),
        source_sha256=recording['source_sha256'],wrist=str(wrist),wrist_sha256=sha256(wrist),
        hand_dir=str(output/'hand'),hand_trajectory_sha256=sha256(output/'hand/trajectory.npz'),
        hand_manifest_sha256=sha256(output/'hand/manifest.json'),start_s=float(start),end_s=float(end),
        unit=unit,hand_name=hand_name,rigid_name=rigid_name,rigid_id=wrist_data['rigid_id'],
        marker_ids=wrist_data['marker_ids'],sample_fps=fps,sampled_frames=len(indices),
        note='Original source row indices and receipt timeline retained; relative wrist is invariant to a common world-frame rigid transform.')
    path=output/'recording.json'
    path.write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f'已生成：{path}\n选段：{start}–{end} s，AKO 有效 {len(indices)}/{len(indices)} 帧',flush=True)
    return path


def main(argv=None):
    parser=argparse.ArgumentParser(description='离线准备原录制区间的 RM65/Gaia 回放输入，不连接设备')
    parser.add_argument('--session',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--start',type=float,required=True)
    parser.add_argument('--end',type=float,required=True)
    parser.add_argument('--unit',choices=UNIT_SCALE,required=True)
    parser.add_argument('--hand-name',default='RightHandSys1')
    parser.add_argument('--rigid-name',default='Rigid1')
    parser.add_argument('--fps',type=float,default=100.)
    args=parser.parse_args(argv)
    output=args.output or OUTPUT_ROOT/'retargeting'/f'{args.session.name}_rm65_gaia_{args.start:g}-{args.end:g}'
    try:
        prepare(args.session,output,start=args.start,end=args.end,unit=args.unit,
                hand_name=args.hand_name,rigid_name=args.rigid_name,fps=args.fps)
        return 0
    except (OSError,ValueError,KeyError,RuntimeError) as error:
        print(f'准备失败：{error}',flush=True);return 1


if __name__=='__main__':raise SystemExit(main())
