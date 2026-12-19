"""Pass 3: render the 2D broadcast-style video along the camera path (GPU).
Usage: python render.py VIDEO PATH.npz OUT.mp4 [start_s] [dur_s]
"""
import subprocess, sys, threading, queue, math
import numpy as np
import torch
import torch.nn.functional as F
import geo

video, pathf, out = sys.argv[1:4]
start = float(sys.argv[4]) if len(sys.argv) > 4 else 0.0
dur = float(sys.argv[5]) if len(sys.argv) > 5 else None
P = np.load(pathf)
pfps = float(P["fps"])
S, W, H = 1920, 1920, 1080
Y0, CH = 400, 1216                       # vertical crop of the fisheye we need
FPS = 30000 / 1001
dev = "cuda"

inp = ["ffmpeg", "-v", "error", "-hwaccel", "cuda", "-ss", f"{start:.3f}", "-i", video]
if dur:
    inp += ["-t", str(dur)]
dec = subprocess.Popen(inp + ["-vf", f"crop={S}:{CH}:0:{Y0}", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, bufsize=S * CH * 6)
enc_cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", "30000/1001", "-i", "-",
           "-ss", f"{start:.3f}", "-i", video]
if dur:
    enc_cmd += ["-t", str(dur)]
enc_cmd += ["-map", "0:v", "-map", "1:a?", "-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr",
            "-cq", "21", "-b:v", "0", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
            "-movflags", "+faststart", "-shortest", out]
enc = subprocess.Popen(enc_cmd, stdin=subprocess.PIPE)

qin, qout = queue.Queue(8), queue.Queue(8)


def reader():
    while True:
        buf = dec.stdout.read(S * CH * 3)
        if len(buf) < S * CH * 3:
            qin.put(None); return
        qin.put(buf)


def writer():
    while True:
        b = qout.get()
        if b is None:
            enc.stdin.close(); return
        enc.stdin.write(b)


threading.Thread(target=reader, daemon=True).start()
wt = threading.Thread(target=writer); wt.start()

# output pixel grid (camera coords before rotation)
v, u = torch.meshgrid(torch.arange(H, device=dev) - H / 2 + 0.5,
                      torch.arange(W, device=dev) - W / 2 + 0.5, indexing="ij")
t_path = np.arange(len(P["yaw"])) / pfps
half_fov = math.radians(200) / 2
k = 0
with torch.no_grad():
    while True:
        buf = qin.get()
        if buf is None:
            break
        t = start + k / FPS
        yaw, pitch, hfov = (float(np.interp(t, t_path, P[c])) for c in ("yaw", "pitch", "hfov"))
        f = (W / 2) / math.tan(hfov / 2)
        cp, sp, cy, sy = math.cos(pitch), math.sin(pitch), math.cos(yaw), math.sin(yaw)
        y2 = v * cp - f * sp
        z2 = v * sp + f * cp
        x3 = u * cy + z2 * sy
        z3 = -u * sy + z2 * cy
        n = torch.sqrt(x3 * x3 + y2 * y2 + z3 * z3)
        theta = torch.acos(torch.clamp(z3 / n, -1, 1))
        phi = torch.atan2(y2, x3)
        r = theta / half_fov * geo.RAD
        mx = geo.CX + r * torch.cos(phi)
        my = geo.CY + r * torch.sin(phi) - Y0
        grid = torch.stack([(mx + 0.5) / S * 2 - 1, (my + 0.5) / CH * 2 - 1], -1)[None]
        img = torch.frombuffer(bytearray(buf), dtype=torch.uint8).to(dev, non_blocking=True)
        img = img.view(CH, S, 3).permute(2, 0, 1)[None].float()
        o = F.grid_sample(img, grid, mode="bicubic", padding_mode="zeros", align_corners=False)
        o = o[0].clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy()
        qout.put(o.tobytes())
        k += 1
        if k % 1800 == 0:
            print(f"{k / FPS / 60:.1f} min rendered", flush=True)
qout.put(None); wt.join(); enc.wait()
print("done", k)
