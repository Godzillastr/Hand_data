"""读取已有 Gaia AKO 轨迹，同步回放右手机械手和动画，并保存运行日志。"""
import argparse
from datetime import datetime
import json
import math
import os
from pathlib import Path
import sys
import time

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def parse_arguments(argv):
    """读取轨迹目录、串口和运行模式；在连接设备前拒绝无效的等待参数。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--python', help='动画解释器，默认使用 config/runtime.json 的 mimic 环境')
    parser.add_argument('--output', type=Path, help='已有 AKO 轨迹目录；默认使用项目内的示例轨迹')
    parser.add_argument('--hardware-python', help='SDK 解释器，默认使用配置中的 hand 环境')
    parser.add_argument('--port', help='右手串口，默认自动检测')
    parser.add_argument('--home-wait', type=float, default=10., help='机械回零固定等待秒数，默认 10')
    parser.add_argument('--skip-home', action='store_true', help='跳过启动时的机械回零及等待')
    parser.add_argument('--start-delay', type=float, default=.5, help='共同起点提前量，0.2–5 秒')
    parser.add_argument('--log-dir', type=Path, help='不存在的新日志目录，须在录制/轨迹目录之外')
    parser.add_argument('--dry-run', action='store_true', help='仅检查轨迹和解释器，不打开窗口或连接设备')
    parser.add_argument('--diagnostics', action='store_true',
                        help='实物各阶段额外读取电机状态/位置，写入日志；不改变轨迹时轴')
    parser.add_argument('--demo', action='store_true', help='使用虚拟手，不连接实物')
    parser.add_argument('--headless', action='store_true', help='仅 --demo：不打开动画窗口')
    args = parser.parse_args(argv)
    if not math.isfinite(args.home_wait) or args.home_wait <= 0:
        parser.error('--home-wait 必须是有限正数')
    if not math.isfinite(args.start_delay) or not .2 <= args.start_delay <= 5.:
        parser.error('--start-delay 必须在 0.2 到 5 秒之间')
    if args.headless and not args.demo:
        parser.error('--headless 只能与 --demo 一起使用')
    return args


def select_animation_python(override):
    """选择动画依赖所在的解释器；保留 venv 符号链接，避免误用基础环境。"""
    from modules.common.paths import runtime_python
    interpreter = Path(os.path.abspath(Path(override or runtime_python('mimic')).expanduser()))
    if not interpreter.is_file():
        raise FileNotFoundError(f'解释器不存在：{interpreter}；请修改 config/runtime.json')
    return interpreter


def create_sync_session(args, trajectory, hardware_runtime):
    """将已检查的轨迹、硬件环境和参数交给进程通信会话，创建独立日志目录。"""
    from modules.common.paths import OUTPUT_ROOT
    from modules.retargeting.gaia_sync import SyncSession
    options = dict(output=str(trajectory['directory']), hardware_python=str(hardware_runtime[0]),
                   port=args.port, skip_home=args.skip_home,
                   home_wait=0. if args.skip_home else (.1 if args.demo else args.home_wait),
                   start_delay=args.start_delay, demo=args.demo, diagnostics=args.diagnostics)
    log_dir = args.log_dir or OUTPUT_ROOT / 'retargeting/sync_runs' / datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    return SyncSession(options, log_dir, trajectory=trajectory, hardware_runtime=hardware_runtime)


def print_validation_report(args, trajectory, hardware_runtime):
    """输出帧数、时长、角度范围和 SDK 发现结果，明确本次未连接硬件。"""
    from notebooks.replay_gaia_ako import trajectory_summary
    interpreter, info = hardware_runtime
    report = dict(**trajectory_summary(trajectory), mechanical_home=not args.skip_home,
                  home_wait_s=0. if args.skip_home else args.home_wait,
                  hardware_connected=False, hardware_python=str(interpreter),
                  **info, **trajectory['hashes'])
    print(json.dumps(report, ensure_ascii=False, indent=2))


def main(argv=None):
    """轨迹输入 → 校验 → 暂停首帧 → 硬件准备与同步回放 → 清理 → 日志和结果。"""
    # 先解析输入和模式；帮助信息无需加载绘图、优化器或硬件 SDK。
    argv = list(sys.argv[1:] if argv is None else argv)
    args = parse_arguments(argv)
    session = animation = None
    try:
        # 系统 Python 可能缺少动画依赖；必要时切换环境，仍运行本文件的完整主流程。
        interpreter = select_animation_python(args.python)
        if interpreter != Path(os.path.abspath(sys.executable)):
            from workflow._runner import run_module
            return run_module('workflow.retargeting.fzmotion_gaia_sync', argv, 'mimic', interpreter)

        # 校验时间戳、有效帧、关节限位及动画/指令一致性；只发现 SDK，不导入或连接。
        from notebooks.replay_gaia_ako import DEFAULT_TRAJECTORY
        from modules.retargeting.gaia_sync import load_sync_trajectory, resolve_hardware_python
        trajectory = load_sync_trajectory(args.output or DEFAULT_TRAJECTORY)
        hardware_runtime = resolve_hardware_python(args.hardware_python, demo=args.demo)
        if args.dry_run:
            print_validation_report(args, trajectory, hardware_runtime)
            return 0

        # 用已检查的数据准备会话，日志写入 events.jsonl、hardware.log 和最终 result.json。
        # 此时尚未启动硬件进程。
        session = create_sync_session(args, trajectory, hardware_runtime)
        print(f'{"DEMO（虚拟手）" if args.demo else "Gaia 实物同步"}；日志：{session.log_dir}', flush=True)

        # 先显示暂停首帧，让回零等待也有画面；无窗口模式只允许使用虚拟手。
        if not args.headless:
            import matplotlib.pyplot as plt
            from modules.visualization.gaia_sync import open_frozen_animation
            animation = open_frozen_animation(session)

        # 子进程先初始化链路，按选项决定是否机械回零，再配置 LPF、使能并核验状态。
        # 各阶段等待 SDK 实际发送结束；通过准备检查后才约定共同起点。
        # SDK 必须在独立硬件环境运行，窗口绘制不能阻塞它按轨迹时间发送位置指令。
        if animation is None or not animation.closed:
            session.launch()
            if animation is not None:
                animation.timer.start()

            # 动画按成功发送的帧更新。窗口完成后保留最终画面，直至用户关闭。
            # 无窗口演示则持续接收硬件消息，收到终态后自动退出。
            if animation is not None:
                while not animation.closed:
                    plt.pause(.01)
            else:
                while session.state not in session.TERMINAL:
                    session.poll()
                    time.sleep(.01)

        # 正常完成或窗口取消后，等待子进程软件回零、下使能和关闭，再读取最终结果。
        session.shutdown()
        if session.state != 'finished':
            print(f'同步未完成：{session.result}', file=sys.stderr)
            return 130 if session.state == 'cancelled' else 1
        print(json.dumps(session.result, ensure_ascii=False, indent=2))
        return 0
    except KeyboardInterrupt:
        if session is not None:
            session.cancel('keyboard_interrupt')
        print('已请求停止同步，等待硬件清理。', file=sys.stderr)
        return 130
    except (OSError, ValueError, KeyError, RuntimeError, ImportError) as exc:
        if session is not None:
            session.cancel('main_error: ' + str(exc))
        print(f'无法同步 Gaia 硬件与动画：{exc}', file=sys.stderr)
        return 1
    finally:
        # 异常和 Ctrl-C 也必须先请求停止，再等硬件清理；shutdown 可安全重复调用。
        if animation is not None:
            animation.close()
            plt.close(animation.figure)
        if session is not None:
            session.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
