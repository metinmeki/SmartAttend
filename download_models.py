"""Download the two OpenCV face models (about 39 MB in total) into ./models"""
import os
import sys
import urllib.request

MODELS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models")

MODELS = {
    "face_detection_yunet_2023mar.onnx": [
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    ],
    "face_recognition_sface_2021dec.onnx": [
        "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
        "https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx",
    ],
}


def download(name, urls):
    path = os.path.join(MODELS_DIR, name)
    if os.path.exists(path) and os.path.getsize(path) > 100_000:
        print(f"[ok] {name} already exists")
        return True
    for url in urls:
        try:
            print(f"Downloading {name} ...")
            urllib.request.urlretrieve(url, path)
            if os.path.getsize(path) > 100_000:  # real model, not a Git LFS pointer file
                print(f"[ok] {name} ({os.path.getsize(path) / 1e6:.1f} MB)")
                return True
        except Exception as e:  # try the next mirror
            print(f"  failed from {url}: {e}")
    print(f"[!!] Could not download {name}. Download it manually from github.com/opencv/opencv_zoo "
          f"and put it in the models/ folder.")
    return False


if __name__ == "__main__":
    os.makedirs(MODELS_DIR, exist_ok=True)
    ok = all([download(n, u) for n, u in MODELS.items()])
    sys.exit(0 if ok else 1)
