import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
from scipy.spatial.transform import Rotation


def pose(identity, name, p, r):
    return dict(id=identity,name=name,**dict(zip('xyz',p)),
                **dict(zip(('qx','qy','qz','qw'),Rotation.from_matrix(r).as_quat())))


class PrepareTests(unittest.TestCase):
    def test_untracked_hand_and_nonfinite_confidence_are_rejected(self):
        from modules.retargeting.prepare_rm65_replay import relative_wrist
        frame=dict(rigid_bodies=[dict(pose(3,'Rigid1',[0,0,0],np.eye(3)),is_tracked=True)],
            custom_skeletons=[dict(name='RightHandSys1',type=1,bones=[
                dict(pose(0,'RightHand',[10,0,0],np.eye(3)),confidence=1)])],
            markers=[dict(id=20300+i,name=f'Rigid1Marker{20300+i}') for i in range(3)])
        frame['custom_skeletons'][0]['is_tracked']=False
        with self.assertRaises(ValueError):relative_wrist(frame,'RightHandSys1','Rigid1','mm')
        frame['custom_skeletons'][0]['is_tracked']=True
        frame['custom_skeletons'][0]['bones'][0]['confidence']=float('nan')
        with self.assertRaises(ValueError):relative_wrist(frame,'RightHandSys1','Rigid1','mm')

    def test_reference_identity_change_between_sampled_rows_is_rejected(self):
        from modules.retargeting.prepare_rm65_replay import collect_relative_wrist
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'mocap_raw.jsonl'
            rows=[]
            for identity in [3,4,3]:
                frame=dict(rigid_bodies=[dict(pose(identity,'Rigid1',[0,0,0],np.eye(3)),is_tracked=True)],
                    custom_skeletons=[dict(name='RightHandSys1',type=1,bones=[
                        dict(pose(0,'RightHand',[10,0,0],np.eye(3)),confidence=1)])],
                    markers=[dict(id=20300+i,name=f'Rigid1Marker{20300+i}') for i in range(3)])
                rows.append(dict(data=frame))
            p.write_text(''.join(json.dumps(r)+'\n' for r in rows))
            with self.assertRaises(ValueError):
                collect_relative_wrist(p,'RightHandSys1','Rigid1','mm',np.array([0,2]))

    def test_relative_wrist_composes_object_inverse_and_is_world_frame_invariant(self):
        from modules.retargeting.prepare_rm65_replay import relative_wrist
        obj_r=Rotation.from_euler('z',90,degrees=True).as_matrix()
        rel_r=Rotation.from_euler('x',30,degrees=True).as_matrix()
        obj_p=np.array([100.,200.,300.]);hand_p=np.array([100.,210.,300.])
        def frame(op,orr,hp,hr):
            return dict(rigid_bodies=[dict(pose(3,'Rigid1',op,orr),is_tracked=True)],
                custom_skeletons=[dict(name='RightHandSys1',type=1,bones=[
                    dict(pose(0,'RightHand',hp,hr),confidence=1)])],markers=[
                    dict(id=20300+i,name=f'Rigid1Marker{20300+i}') for i in range(3)])
        result=relative_wrist(frame(obj_p,obj_r,hand_p,obj_r@rel_r),'RightHandSys1','Rigid1','mm')
        np.testing.assert_allclose(result['position_mm'],[10,0,0],atol=1e-12)
        np.testing.assert_allclose(result['rotation_object_hand'],rel_r,atol=1e-12)
        transform=Rotation.from_euler('xyz',[15,25,-40],degrees=True).as_matrix()
        shift=np.array([400,-50,200])
        changed=relative_wrist(frame(transform@obj_p+shift,transform@obj_r,
            transform@hand_p+shift,transform@obj_r@rel_r),'RightHandSys1','Rigid1','mm')
        np.testing.assert_allclose(changed['position_mm'],result['position_mm'],atol=1e-12)
        np.testing.assert_allclose(changed['rotation_object_hand'],rel_r,atol=1e-12)
        self.assertEqual(changed['marker_ids'],[20300,20301,20302])

    def test_interval_indices_keep_original_global_indices_and_bracket_endpoints(self):
        from modules.retargeting.prepare_rm65_replay import interval_indices
        t=np.arange(0.,1.001,.05)
        indices=interval_indices(t,10,.33,.77)
        np.testing.assert_array_equal(indices,[6,8,10,12,14,16])
        self.assertLessEqual(t[indices[0]],.33)
        self.assertGreaterEqual(t[indices[-1]],.77)

    def test_retargeter_rejects_bad_explicit_indices_before_solver_or_output_creation(self):
        from modules.retargeting.fzmotion_gaia import retarget_recording
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            recording=dict(session=root/'source',times=np.array([0.,.1,.2]))
            for indices in ([1,1],[2,1],[-1,1],[0,3],[0.,1.]):
                with self.assertRaises(ValueError):
                    retarget_recording(recording,root/'result',source_indices=np.asarray(indices))
            self.assertFalse((root/'result').exists())


if __name__=='__main__': unittest.main()
