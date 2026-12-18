# Summit Autonomy: Project Recap and Developer Handoff

Status as of 2026-12-18. Owner: Thilo Bleumer. Repository: https://github.com/superdupercharged/summit_autonomy

This document collects everything discussed and decided so far (planning conversations held in German on 2026-12-18, including an earlier same-day handoff). It is meant as the starting brief for development work. No code exists yet and no hardware from the shopping shortlist has been purchased.

---

## 1. Project goal

Build an autonomy stack for a **Traxxas Summit 1/10 RC truck** that drives autonomously on **sidewalks next to roads in Germany**, later navigating with **OpenStreetMap (OSM)**.

### Hard requirements and constraints

- **Primary sensor: one front camera.** GPS + IMU (EKF fusion) is optional and only needed later for OSM localization and intersection routing.
- **Phase 1 (sidewalk following) does NOT need GPS or IMU.** The front camera is enough to test MIMIC, train the student and stay on the sidewalk. GPS and IMU/compass come later so the truck knows where it is on the map, which way it faces and where to turn.
- **True metric depth (meters) is required.** Relative depth alone is not enough. Needed for:
  - braking distance at speed,
  - narrow gaps vs. vehicle width,
  - curb height vs. wheel size,
  - planner / costmap / emergency stop.
- **Thilo does NOT want to record 50 hours of driving data.** All policy approaches must be low-data or zero-data.
- **All training, distillation and Hailo compilation happens offline on "Heavy"**, Thilo's Linux workstation.

---

## 2. Hardware

### 2.1 Inventory and roles

| Component | Status | Role |
|---|---|---|
| Traxxas Summit 1/10 | owned | vehicle |
| Raspberry Pi 5, **4 GB** | planned | data collection, orchestration, light control/policy |
| Hailo-8 accelerator (AI HAT+ or M.2 module) | planned | onboard perception: depth + segmentation |
| Raspberry Pi Camera Module V2.1 | owned (verified from photo 2026-12-18) | first prototype camera |
| Microsoft **Kinect v1 (Xbox 360)** on Fischertechnik rig with XT60 power plug | owned (verified from photo 2026-12-18) | temporary metric depth ground-truth rig |
| Heavy (Linux workstation) | owned | offline training, distillation, ONNX export, HEF compilation |
| Jetson Orin Nano | optional, later | only if large transformers (e.g. MIMIC) must run onboard in FP16/TensorRT |
| GPS + IMU | optional, later (Phase 3) | EKF localization for OSM routing |

**Heavy specs:** 12-core CPU, ~125 GB RAM, NVIDIA RTX 3090 (24 GB), runs Docker and Ollama, 2x 4 TB HDDs (used as data archive).

### 2.2 Raspberry Pi 5: why 4 GB

- The 8 GB version costs about EUR 50 more, not worth it for pure data collection and orchestration.
- 4 GB is enough even with the Hailo running: the neural network runs entirely on the Hailo chip, so the Pi needs little RAM. A lean Linux without desktop + camera buffers + Hailo driver + control + data logger typically uses 1 to 2 GB.
- 4 GB would only get tight if large models run on the Pi CPU or large 3D maps are kept in RAM.
- Pi 5 offers 2x USB 3.0, 2x CSI, and PCIe.

### 2.3 Hailo-8 basics

- Dedicated NPU, about 2 to 3 W, up to 26 TOPS, designed for INT8.
- Workflow:
  1. **On Heavy (offline):** train in PyTorch, export to ONNX, compile once with the **Hailo Dataflow Compiler** into a **.hef** file (INT8 quantized).
  2. **On the Pi 5 (live):** a Python or C++ script sends each camera frame over PCIe to the Hailo-8 and gets the depth map and sidewalk segmentation back within milliseconds. The Pi CPU stays free for control, OSM route and logging.

### 2.4 PCIe and storage constraint (important)

- The Pi 5 has **only one PCIe connector**. The Raspberry Pi AI HAT+ occupies it.
- To run Hailo-8 and an NVMe SSD at the same time, either:
  - use a **Dual-M.2 HAT with PCIe switch** (one slot for an M.2 Hailo-8 module, one for NVMe), or
  - attach the SSD via **USB 3.0** (fast enough for data recording) and keep PCIe free for the Hailo.
- **microSD is fine to start** (V30/A2, e.g. SanDisk Extreme or Samsung PRO Plus) when recording compressed H.264 front-camera video plus small logs (about 2 to 5 MB/s).
- microSD becomes a problem when:
  - recording Kinect ground truth (16-bit depth + RGB at 30 Hz is 20 to 50 MB/s or thousands of single files; many cards' write cache collapses, causing frame drops),
  - battery fails in the field while OS and logger write to the same card (filesystem corruption risk),
  - copying large datasets to Heavy (USB 3.0 SSD is much faster).
- Recommendation: start with a fast microSD; add a small USB 3.0 SSD if Kinect recordings drop frames or copying gets annoying.
- **SSD size: 500 GB (512 GB) is the sweet spot.**
  - Normal driving with compressed video + sensor data: ~10 GB per hour.
  - Kinect ground truth (depth + RGB): ~60 to 100 GB per hour.
  - Heavy's HDDs are the archive; the truck SSD is only a buffer for a few runs. 256 GB works in a pinch; 1 TB only if the price difference is tiny.

### 2.5 Cameras

**Raspberry Pi Camera Module V2.1 (owned):**
- Usable for the first prototype and the MIMIC check on Heavy; native on Pi 5, enough resolution and FPS.
- Needs a **Raspberry Pi 5 camera cable, 15-pin to 22-pin** (about EUR 3). Must be a camera cable, not a display cable.
- Limitations: only ~62 deg horizontal FOV, no HDR.

**Recommended upgrade: Raspberry Pi Camera Module 3 Wide** (~102 deg, HDR, autofocus, about EUR 35 at the time of discussion). Curbs and obstacles right next to the truck are much more visible with a wide angle.
- **Use the regular version, NOT NoIR.** NoIR = no infrared-cut filter, meant for night vision with IR illuminators. In daylight, grass, trees and clothing reflect lots of IR, giving a strong pink/purple cast (green lawn looks whitish pink). MIMIC, Depth Anything and segmentation models are trained on normal RGB and get confused by these false colors.
- Alternative: **Arducam 12MP IMX708 120 deg M12 manual focus** (same IMX708 HDR sensor, fixed M12 lens, no autofocus mechanism, more vibration resistant).
- **Decide on the final camera BEFORE recording serious Kinect training data**, because switching to wide angle changes perspective and focal length.

### 2.6 Kinect v1 ground-truth rig

Correction from the photo (2026-12-18): the sensor is a **Kinect v1 (Xbox 360), not a Kinect v2**. Earlier notes referring to "Kinect v2" mean this device.

- Structured light (IR dot pattern), range about 0.8 to 4 m, **USB 2.0**, runs comfortably on the Pi 5.
- Power: **12 V DC, about 1.0 to 1.1 A** in operation (about 12 to 13 W, briefly up to ~1.5 A when the tilt motor moves).
- Already mounted on a Fischertechnik frame with an XT60 power plug. Check polarity at the small terminal with a multimeter before connecting.
- Even more sensitive to sunlight outdoors than v2. Works only under **heavy overcast, in shade, or at dusk**. Test once at dusk in front of the house.
- **Not a permanent truck sensor** (bulky, needs power, sun-blind). Role: free, temporary ground-truth rig to capture metric depth from low RC height for one-time offline fine-tuning on Heavy.
- (Earlier notes about the v2: heavy, bulky, 12 V / 3S LiPo, USB 3.0, outdoor range ~3 to 4.5 m, blind in direct sun.)
- **Winter is ideal:** grey overcast days or early dusk (from ~16:00) have little direct IR sunlight; Kinect v1 then gives clean depth maps outdoors up to about 3.5 to 4 m.
  - Puddles and reflective wet asphalt swallow the IR pattern and create black holes. Irrelevant for training: invalid pixels are masked out in the loss.
  - Keep the battery warm (cold LiPo sags faster). Start warm from the house; 15 to 20 minutes per recording run is plenty.

**Mobile 12 V power options for the Kinect (XT60):**
- **3S LiPo directly (simplest):** 11.1 V nominal (12.6 V full) fits directly. Add a small LiPo alarm so it never drops below ~10.5 V.
- **2S or 4S pack from the truck:** add a small 12 V DC-DC converter (min. 2 A; boost for 2S, buck for 4S).
- **USB-C power bank with PD:** a 12 V PD trigger cable (~EUR 6) to XT60.

---

## 3. Perception stack

### 3.1 Models discussed

- **Depth Anything V2** (Small 24.8M / Base 97.5M / Large 335.3M / Giant 1.3B params). Outputs relative depth (0 to 1); metric via fine-tuning or Prompt Depth Anything.
- **Depth Anything At Any Condition (DA-AC):** robust in rain / fog / dusk.
- **Re-Depth Anything** (arXiv 2512.17908): self-supervised test-time refinement via diffusion priors without labels.
- **Video Depth Anything**, **YOLO26 depth variants** (mentioned).

### 3.2 Decision: Kinect fine-tuning vs. Re-Depth Anything

One-time **offline fine-tuning with Kinect ground truth on Heavy** is clearly better for real time + real meters. Test-time refinement is too slow on edge hardware and, without a scale anchor, does not automatically give reliable meters.

### 3.3 Hailo-8 Model Zoo check (verified 2026-12-18)

- **depth_anything_v2_vits** (224x224) is officially in the Hailo-8 Model Zoo as .hef: **43.5 FPS** (batch 1) on Hailo-8, ~21.6 FPS on Hailo-8L.
  https://github.com/hailo-ai/hailo_model_zoo/blob/master/docs/public_models/HAILO8/HAILO8_zero_shot_depth_estimation.rst
- **Semantic segmentation** (incl. Cityscapes sidewalk/road):
  - **stdc1**: 58 FPS at 1024x1920
  - **fcn8_resnet_v1_18**: 42 FPS
  - **deeplab_v3_mobilenet_v2**: 121 FPS at 513x513
  https://github.com/hailo-ai/hailo_model_zoo/blob/v2.15/docs/public_models/HAILO8/HAILO8_semantic_segmentation.rst

### 3.4 Key paper: "Seeing to Drive on a Single Board" (Nov 2026)

- Paper: https://arxiv.org/abs/2611.32718
- Model: **DANIEL student depth**: https://huggingface.co/itaimizlish/daniel-student-depth
- Tested on exactly Pi 5 + Hailo-8L for outdoor ground robots.
- Finding: INT8 attention in DAv2 loses accuracy on Hailo (91 % of softmax weights are below one INT8 step).
- Solution: distill DAv2-Large into an **attention-free ResNet-34 U-Net (24.5M params)**: 27.1 FPS already on Hailo-8L, Pearson 0.99993 vs. float, much better obstacle depth (AbsRel 0.197 vs. 0.334).
- Implication: strong candidate architecture for our depth student, fine-tuned to metric scale with Kinect data.

---

## 4. Driving policy

### 4.1 Reference models

- **UCLA Navigation Model Zoo:** https://huggingface.co/UCLA-VAIL/Navigation-Model-Zoo-Public. Ready-made ONNX models (NoMaD, CityWalker, MBRA, S2E, MIMIC) for inference only. Not trainable from the .onnx files; training goes through the respective PyTorch repos.
- **MIMIC** (ICRA 2026): https://github.com/VAIL-UCLA/MIMIC, arXiv:2603.22527. Sidewalk autopilot by UCLA-VAIL and Coco Robotics.
  - Trained on ~50 h teleoperation + Corrective Behavior Expansion (synthetic correction maneuvers).
  - Input: 16 RGB frames (5 Hz, 288x512). Output: 15 waypoints (x, y, yaw) over 0.2 to 5.0 s.
  - 79M params / 318 MB (ViT encoder).
  - Does NOT run on Pi 5 CPU or Hailo-8 (too large, 5D ViT input). Would need Orin Nano (TensorRT FP16) or distillation on Heavy.
- Other policies mentioned: AutoVLA (NeurIPS 2025), Poutine (3B VLM), a 2025 thesis (Traxxas RC + Orin Nano + stereo RGB-D + behavioral cloning from PWM), SAC in Gazebo.

### 4.2 Three low-data options

1. **0 h driving data (classic planner):** Pure Pursuit or Nav2 costmap directly on Hailo-8 segmentation (sidewalk mask) + metric depth + OSM route. Fastest path to driving.
2. **~1 to 3 h driving data (small own CNN policy):** 4 to 5 layer CNN (PilotNet style) or MobileNetV3-Small (96x96 to 160x120, INT8 via ONNX Runtime / NCNN, 20 to 30+ Hz on Pi 5 CPU or on Hailo-8). Trained offline on Heavy on INT8 Hailo outputs (depth + segmentation [+ RGB] + OSM heading) -> (steering, throttle) or short action chunks. Train on INT8 outputs (not FP32), balance straight vs. curves, include recovery demos from the curb.
3. **MIMIC distillation (only a few hours of video):** first test mimic.onnx offline on Heavy on German sidewalk videos. If the path looks good, use MIMIC as teacher / pseudo ground truth and train a small CNN student for Pi 5 / Hailo-8.

### 4.3 Chosen direction: MIMIC teacher, small CNN student

Thilo's plan: **MIMIC as teacher, small CNN as student**, where MIMIC gets RGB and the student gets the perception output directly.

- **Teacher (MIMIC, on Heavy):** gets RGB video sequences (16 frames), produces 15 waypoints per timestep as training targets.
- **Student (small CNN):** gets the depth map and segmentation masks (e.g. sidewalk, road, obstacle) as compact channels for the same timestep and learns to predict the same waypoints.
- Advantage: the CNN no longer has to learn what a sidewalk looks like in sun, shade, rain or leaves; the Hailo perception does that. The CNN essentially learns geometry and lane keeping.
- Practical points:
  1. **Real INT8 outputs for training:** generate student training depth/segmentation with the same quantized INT8 models that will run on the Hailo, not FP32. Otherwise the CNN trips over quantization artifacts live.
  2. **Motion via frame stacking:** MIMIC sees 16 frames of history and recognizes walking pedestrians. Stack the last 3 to 4 depth/segmentation frames as input channels.
  3. **Reality check before training:** record a few short videos from RC height on German sidewalks and run mimic.onnx on Heavy. Only if predicted waypoints sit cleanly on the sidewalk is distillation worth it.
  4. Later, for intersections, add the OSM heading as a small extra input.

---

## 5. OpenStreetMap navigation references (Phase 3)

- **osmAG-Nav** (arXiv 2603.28271, ROS2 + Nav2)
- **Shared Guide Dog 4.0** (ros2-sgd4.0 on GitHub): sidewalk routing + keep-right + JOSM plugin osm2x
- **vox_nav** (NMBURobotics)
- **Field-deployable GNSS+IMU ROS2 stack** (arXiv 2609.28933)
- **IEEE paper on boundary following with OSM heading**

(Exact URLs for these were not recorded in the conversation; look them up by name.)

---

## 6. Hardware shopping shortlist (2026-12-18, NOTHING PURCHASED)

Prices are amazon.de / shop prices as seen on 2026-12-18 and will change. Thilo asked once to buy the Gens ace LiPo, then said "Stop" before anything was opened or ordered. **None of these items have been bought.**

### 6.1 500 GB compact USB SSD (for the Pi 5)

| Product | Price | Note | Link |
|---|---|---|---|
| Intenso NEXA externe USB-SSD 500 GB, USB-A & C dual-port stick (recommended, "best value") | EUR 76.49 (list 89.99) | compact stick, USB-A on Pi, USB-C on Heavy, no cable mess | https://www.amazon.de/dp/B0HN81MKCP |
| SSK SSD extern 500 GB, portable NVMe, up to 1050 MB/s | EUR 84.99 (list 99.99) | faster alternative | https://www.amazon.de/dp/B0BZCPDMYG |
| Intenso TX100 500 GB, USB 3.2 Gen 1x1 | EUR 89.40 | compact | https://www.amazon.de/dp/B0CM29XSKY |
| SanDisk Portable SSD 500 GB, USB-C, up to 1000 MB/s, 2 m drop protection ("top rated") | EUR 111.33 (list 116.99) | rugged | https://www.amazon.de/dp/B0H4HKMBB4 |

Delivery before Christmas was not verified.

### 6.2 Camera

| Product | Price seen | Link |
|---|---|---|
| Raspberry Pi Camera Module 3 Wide (official, 12 MP, HDR, autofocus; regular, NOT NoIR) | e.g. EUR 41.94 amazon.de, EUR 39.95 Melopero | https://www.amazon.de/dp/B0BRY6VLR6 , https://melopero.com/products/raspberry-pi-camera-module-3-wide |
| Arducam Camera Module 3 Wide, manual focus, 12 MP IMX708, 120 deg M12 (vibration resistant) | EUR 50.99 mybotshop.de | https://www.mybotshop.de/Arducam-12MP-IMX708-HDR-120-Camera-Module-with-M12-Lens_2 |
| Raspberry Pi 5 camera cable 15-pin to 22-pin | ~EUR 3 | not yet selected |

Verify the exact listing is the non-NoIR Wide version before buying.

### 6.3 Mobile 12 V power for the Kinect v1

| Product | Price | Note | Link |
|---|---|---|---|
| USB-C to DC PD cable 12 V 3 A, 1.5 m, 5.5x2.1 mm ("lowest price") | EUR 7.49 (list 8.29) | cheapest if a power bank with 12 V PD output exists; needs DC-to-XT60 adapter | https://www.amazon.de/dp/B0GWRB5VCX |
| Gens ace 3S 11.1 V 2200 mAh LiPo with XT60 | EUR 20.79 (list 25.99) | plugs directly into the Kinect's XT60; needs a LiPo charger (the Summit's may work) + LiPo alarm | https://www.amazon.de/dp/B0FCM5GBH9 |
| 12.6 V 3000 mAh Li-Ion pack with charger ("top rated") | EUR 24.99 (list 26.99) | fully self-contained, charger included | https://www.amazon.de/dp/B0DFCL7R4M |

---

## 7. Phased roadmap

### Phase 0: Data capture and MIMIC validation (Heavy)
- Wire Pi Camera V2.1 to Pi 5 (15-to-22-pin cable), record short H.264 clips from RC height on German sidewalks (microSD is fine).
- Set up a Docker environment on Heavy; run **mimic.onnx** offline (16 frames at 5 Hz, 288x512) on these clips, overlay the 15 predicted waypoints on the video.
- Go/no-go: do waypoints sit cleanly on the sidewalk? If not, fall back to option 1 (classic planner) or option 2 (small CNN with 1 to 3 h data).
- Decide the final camera (V2.1 vs. Camera Module 3 Wide vs. Arducam) before Kinect recordings.

### Phase 1: Onboard perception (Pi 5 + Hailo-8) and metric calibration
- Bring up Hailo-8 on Pi 5 with depth_anything_v2_vits and a Cityscapes segmentation model (stdc1 / fcn8_resnet_v1_18 / deeplab_v3_mobilenet_v2); measure real FPS and latency.
- Record synchronized camera + Kinect v1 depth sessions (overcast / dusk, winter), store on USB SSD.
- Calibrate camera to Kinect (intrinsics/extrinsics) and build the ground-truth dataset; mask invalid depth pixels.
- On Heavy: fine-tune a metric depth model (candidate: DANIEL-style attention-free ResNet-34 U-Net distilled from DAv2-Large), export ONNX, compile .hef, validate on Pi 5.
- Optionally fine-tune segmentation for German sidewalks.

### Phase 2: Driving policy and actuation
- Generate student training data: run the INT8 Hailo models over recorded video, MIMIC teacher on matching RGB for waypoint targets.
- Train small CNN student (depth + segmentation channels, 3 to 4 stacked frames) -> waypoints or steering/throttle; INT8 deploy on Pi 5 / Hailo.
- Waypoint follower (e.g. Pure Pursuit) to steering/throttle.
- RC actuation interface and **safety override** (manual takeover, emergency stop based on metric depth).
- In parallel or as a fallback: option 1 classic planner on segmentation + metric depth.

### Phase 3: OSM sidewalk routing
- Add GPS + IMU with EKF fusion.
- OSM sidewalk routing and intersection decisions (see references in section 5); feed OSM heading into the student as an extra input.

---

## 8. Open decisions to confirm with Thilo before writing code

1. **Software framework:** ROS2 (Nav2, matches osmAG-Nav / SGD 4.0 / vox_nav) vs. a lightweight Python/C++ stack.
2. **RC actuation:** how the Pi drives steering servo and ESC (PWM generation, e.g. hardware PWM or a PWM driver board), and a **safety RC mux** so the transmitter can always take over.
3. **Final camera:** keep V2.1 or switch to Camera Module 3 Wide / Arducam M12 before Kinect data collection.
4. **Hailo form factor and storage:** AI HAT+ + USB SSD vs. M.2 Hailo-8 on a Dual-M.2 HAT with PCIe switch + NVMe.
5. **Kinect power:** which 12 V option (PD cable, 3S LiPo, 12.6 V Li-Ion pack); Pi 5 power supply on the truck.
6. **Policy path:** confirm MIMIC distillation as primary after the Phase 0 check, with classic planner as fallback.
7. **Purchases:** none made yet; Thilo decides what to order.

---

## 9. Working agreements

- Thilo communicates in German; code, docs and commits may be in English.
- Ask before making changes or taking actions (purchases, pushes) on Thilo's behalf.
- Do not invent specs or numbers: verify against sources (Hailo Model Zoo docs, papers, repos) before relying on them.
