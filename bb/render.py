"""Pass 3: render the 2D broadcast-style video along the camera path (GPU).
Usage: python render.py GAME PART [--start S] [--dur S] [--out FILE]
Default: from the part's "start" to the end -> output/Spiel_Teil<PART>_2D.mp4, and the
number of frames is stored in work/parts.json (used by overlay/mkedl/fcpxml/markimport).
With --dur (preview clip) parts.json is not touched."""
import subprocess, sys, threading, queue, math
import numpy as np
import torch
import torch.nn.functional as F
import game, geo

argv = sys.argv[1:]
start = game.arg(argv, "--start", None, float)
dur = game.arg(argv, "--dur", None, float)
out = game.arg(argv, "--out", None)
G = game.load(argv[0]); part = int(argv[1])
video = str(G.parts[part]["video"])
full = start is None and dur is None and out is None
if start is None:
    start = G.parts[part]["start"]
out = out or str(G.o(f"Spiel_Teil{part}_2D.mp4"))
P = np.load(G.w(f"v{part}_path.npz"))
pfps = float(P["fps"])
W, H = 1920, 1080
lmap, lvf, KS = G.lens(part, native=True)    # full lens resolution; KS = lens px / 1920
S = int(round(1920 * KS))
Y0, CH = int(round(400 * KS)), int(round(1216 * KS))   # vertical crop of the fisheye we need
FPS = game.FR
dev = "cuda" if G.gpu and torch.cuda.is_available() else "cpu"
if G.gpu and dev == "cpu":
    print("WARNING: no CUDA - rendering on the CPU (slow)", flush=True)

inp = ["ffmpeg", "-v", "error", *(game.ffmpeg_hw(G) if dev == "cuda" else []), "-ss", f"{start:.3f}", "-i", video]
if dur:
    inp += ["-t", str(dur)]
dec = subprocess.Popen(inp + [*lmap, "-vf", game.vf(lvf, f"crop={S}:{CH}:0:{Y0}"), "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE, bufsize=S * CH * 6)
enc_cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", "30000/1001", "-i", "-",
           "-ss", f"{start:.3f}", "-i", video]
if dur:
    enc_cmd += ["-t", str(dur)]
venc = (["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "21", "-b:v", "0"] if dev == "cuda"
        else ["-c:v", "libx264", "-preset", "medium", "-crf", "20"])
enc_cmd += ["-map", "0:v", "-map", "1:a?", *venc, "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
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
        r = theta / half_fov * geo.RAD * KS
        mx = geo.CX * KS + r * torch.cos(phi)
        my = geo.CY * KS + r * torch.sin(phi) - Y0
        grid = torch.stack([(mx + 0.5) / S * 2 - 1, (my + 0.5) / CH * 2 - 1], -1)[None]
        img = torch.frombuffer(bytearray(buf), dtype=torch.uint8).to(dev, non_blocking=True)
        img = img.view(CH, S, 3).permute(2, 0, 1)[None].float()
        o = F.grid_sample(img, grid, mode="bicubic", padding_mode="zeros", align_corners=False)
        o = o[0].clamp(0, 255).byte().permute(1, 2, 0).contiguous().cpu().numpy()
        qout.put(o.tobytes())
        k += 1
        if k % 1800 == 0:
            print(f"{k / FPS / 60:.1f} min rendered", flush=True)
qout.put(None); wt.join()
if enc.wait() != 0 or k == 0:
    sys.exit(f"render failed ({k} frames)")
if full:
    G.set_frames(part, k)
print("done", k)
