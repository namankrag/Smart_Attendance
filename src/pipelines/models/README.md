# Face models

- `dlib_face_encoder.onnx`: dlib's `dlib_face_recognition_resnet_model_v1.dat` (public domain),
  the same weights in ONNX form. It gives the same 128 numbers as dlib (largest difference seen:
  3e-7), so stored face profiles stay valid. dlib-bin has no BLAS: one face took about 0.9 s
  and blocked every other user meanwhile.
- `face_detection_yunet_2026may.onnx`: YuNet face finder from OpenCV Zoo (MIT, `LICENSE.yunet`),
  unchanged. Used for class photos only.
- `minifasnet_v2.onnx`, `minifasnet_v1se.onnx`: MiniFASNet anti-spoofing models from
  Silent-Face-Anti-Spoofing (Apache-2.0, `LICENSE.minifasnet`), unchanged, in the ONNX form published at
  https://github.com/yakhyo/face-anti-spoofing/releases/tag/weights. Used for face login and registration.
