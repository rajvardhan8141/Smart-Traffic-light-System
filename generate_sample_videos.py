"""Creates four synthetic top-down traffic videos (sample_videos/<road>.mp4) so
the real CV pipeline can be demonstrated without any camera or download."""
import os
import random
import cv2
import numpy as np

W, H, FPS, SECONDS = 640, 360, 15, 30
SIZES = {"motorcycle": (16, 34), "car": (30, 56), "truck": (34, 90), "bus": (38, 120)}
COLS = {"motorcycle": (0, 200, 255), "car": (60, 60, 220), "truck": (70, 140, 60), "bus": (200, 120, 30)}


def make(path, seed, density):
    """Returns ground-truth vehicles (per class) whose centre crosses the count line (y=0.6*H)."""
    rnd = random.Random(seed)
    truth = {k: 0 for k in SIZES}
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    veh = []
    for f in range(FPS * SECONDS):
        img = np.full((H, W, 3), 70, np.uint8)
        cv2.rectangle(img, (170, 0), (470, H), (95, 95, 95), -1)
        for y in range(0, H, 40):
            cv2.line(img, (320, y), (320, y + 20), (230, 230, 230), 2)
        if rnd.random() < density / FPS:
            k = rnd.choices(list(SIZES), weights=[2, 6, 1.2, 1])[0]
            w, h = SIZES[k]
            lane = rnd.choice([205, 285, 355, 430])
            if all(not (v[0] + v[2] // 2 == lane or abs(v[0] + v[2] / 2 - lane) < 40) or v[1] > 110 for v in veh):
                veh.append([lane - w // 2, -h, w, h, k, rnd.uniform(3, 5)])
        for v in veh:
            before = v[1] + v[3] / 2
            v[1] += v[5]
            if before < 0.6 * H <= v[1] + v[3] / 2:
                truth[v[4]] += 1
            cv2.rectangle(img, (int(v[0]), int(v[1])), (int(v[0] + v[2]), int(v[1] + v[3])), COLS[v[4]], -1)
        veh = [v for v in veh if v[1] < H]
        vw.write(img)
    vw.release()
    return truth


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(__file__), "sample_videos")
    os.makedirs(out, exist_ok=True)
    import json
    truth = {}
    for i, (road, d) in enumerate([("north", 1.2), ("south", 0.8), ("east", 0.4), ("west", 1.0)]):
        truth[road] = make(os.path.join(out, f"{road}.mp4"), 100 + i, d)
        print("created", road, "ground truth:", truth[road])
    json.dump(truth, open(os.path.join(out, "ground_truth.json"), "w"))
