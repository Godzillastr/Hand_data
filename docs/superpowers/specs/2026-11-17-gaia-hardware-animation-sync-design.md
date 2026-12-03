# Gaia hardware and AKO animation synchronization

Status: approved by user; implementation and offline verification complete. No hardware has been operated.

## Requested behavior

Add `workflow/retargeting/fzmotion_gaia_sync.py` to replay the same saved AKO
trajectory on Gaia right-hand hardware and in the existing two-panel
FZMotion/Gaia animation. Keep the animation frozen at its initial frame while
hardware is connected, mechanically homed and enabled. Start playback only
after preparation succeeds. Preserve the original trajectory time span.

## Recommended approach

A launcher coordinates two local processes: the configured mimic environment
for visualization and capture/GaiaHand environment for hardware. A local IPC
channel carries readiness, a future shared monotonic start timestamp, current
command/frame status, completion and cancellation. Neither process starts its
own independent playback clock. Validate the complete trajectory and construct
the viewer before hardware preparation. If either preparation fails, do not
begin trajectory playback.

Keep homing definitions and explicit lifecycle calls in a new companion
`notebooks/replay_gaia_ako_sync.ipynb`, preserving the existing notebook and
position-only `replay_on_hand()` behavior. The hardware process runs only the
explicitly designated sync entry cells from this new, project-owned notebook;
the loader never runs existing user notebook cells or saved outputs. It uses
standard-library notebook JSON loading, without requiring a Jupyter kernel.

The hardware preparation sequence follows the inspected notebook's actual
settings: connect right GaiaHand20 with SLCAN/main board, send the unchanged
manufacturer mechanical-zero frame, wait 10 seconds, configure LPF level 3,
wait 0.5 seconds, enable and wait 3 seconds. Expose mechanical-zero waiting as
a finite positive option, defaulting to the current actual 10 seconds. This
is a fixed wait: the SDK does not provide verified mechanical-home completion.
All these delays occur before the playback start timestamp.

After both processes are ready, schedule a shared start slightly in the future.
Send positions with `speed=1, use_broadcast=True`, in validated SDK joint order.
Use the original saved timestamps, validity flags and source frame numbers.
Invalid frames hold the last commanded/displayed pose. Skip superseded overdue
commands rather than accumulating delay. Show lifecycle phase and command
status in the viewer; freeze its trajectory controls during preparation and
playback so seeking or changing speed cannot move hardware unexpectedly.

At normal completion, freeze the final animation and explicitly call
`hand.hand_zero()` in the companion notebook, wait 2 seconds, disable and close.
On window close, Ctrl-C or a send/IPC error, cancel further trajectory commands
and use the same notebook cleanup path when connected. Do not hide homing in
`replay_on_hand()`. Surface cleanup errors without replacing the original error.

Synchronization refers to scheduled commands and rendered trajectory time.
Transport, rendering and motor response introduce delay; without measured
joint feedback this does not establish exact synchronization of physical joint
positions. Record scheduled/actual send times and source-frame indices to make
timing assessable. Never send catch-up bursts after a long rendering delay.

## Alternatives considered

1. Recommended: two runtime processes and one monotonic timeline. Reuses the
   installed SDK and visualization environments, while keeping sends independent
   of slow Matplotlib rendering.
2. One process: simpler threading, but requires installing compatible SDK,
   MuJoCo and SciPy dependencies into one environment and couples failures.
3. Start two existing programs together: small change, but each uses its own
   start time and there is no reliable homing/readiness/cancellation barrier.

## Verification and scope

Add offline tests with fake hardware/time and real saved trajectory data for:
no trajectory commands or animation advancement before readiness; shared start;
timestamp selection and invalid frames; SDK ordering and send arguments;
overdue-frame skipping; cancellation/error cleanup and explicit notebook homing;
workflow help, caller path forwarding and no SDK import in dry-run mode.
Use an offline demonstration to exercise process coordination without hardware.
Run relevant sender/viewer regressions. Do not connect, home or move hardware
during development. Existing notebook modifications remain untouched.
