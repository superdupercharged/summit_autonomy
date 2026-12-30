# summit_autonomy

Autonomy stack for a **Traxxas Summit 1/10 RC truck** that drives on German sidewalks next to roads, later with OpenStreetMap navigation.

## Hardware stack
- **Vehicle:** Traxxas Summit 1/10
- **Onboard compute:** Raspberry Pi 5 (4 GB) + Hailo-8 accelerator (depth + segmentation, INT8 .hef)
- **Camera:** Raspberry Pi Camera Module V2.1 for the prototype; upgrade to Camera Module 3 Wide (non-NoIR) or Arducam IMX708 120 deg M12 under consideration
- **Ground truth:** Microsoft Kinect v1 (Xbox 360) on a Fischertechnik rig, temporary, for metric depth fine-tuning
- **Training:** workstation "Heavy" (12 cores, ~125 GB RAM, RTX 3090 24 GB)
- **Later / optional:** GPS + IMU (EKF) for OSM routing, Jetson Orin Nano

## Approach
- Metric depth from a Hailo-friendly student model, fine-tuned once offline with Kinect data
- Sidewalk segmentation from the Hailo Model Zoo (Cityscapes)
- Driving policy: MIMIC (ICRA 2026) as offline RGB teacher on Heavy, distilled into a small CNN student that takes INT8 depth + segmentation; classic planner as fallback
- No 50 h data collection: low-data strategies only

## Status (2026-12-18)
Planning complete, no code yet, no shortlisted hardware purchased. Next step: record sidewalk clips from RC height and validate mimic.onnx offline on Heavy.

## Camera live page
Watch the Pi camera on a phone over the Pi's own Wi-Fi: see [camera_stream](camera_stream/README.md) (German).

## Documentation
See **[PROJECT_RECAP.md](PROJECT_RECAP.md)** for the full handoff: hardware decisions, Hailo benchmarks, papers and repos, shopping shortlist, roadmap and open decisions.
