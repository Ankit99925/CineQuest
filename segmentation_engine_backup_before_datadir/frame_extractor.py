import cv2
import os


def extract_frames(video_path, output_dir, interval=1):
    # 🔥 Clear old frames
    if os.path.exists(output_dir):
        for f in os.listdir(output_dir):
            if f.endswith(".png"):
                os.remove(os.path.join(output_dir, f))
    else:
        os.makedirs(output_dir)

    cap = cv2.VideoCapture(video_path)

    if not cap.isOpened():
        print("Error: Cannot open video")
        return

    fps = cap.get(cv2.CAP_PROP_FPS)
    frame_interval = int(fps * interval)

    count = 0
    saved = 0

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        if count % frame_interval == 0:
            filename = f"{output_dir}/frame_{saved}.png"
            cv2.imwrite(filename, frame)
            saved += 1

        count += 1

    cap.release()
    print(f"Saved {saved} frames")
