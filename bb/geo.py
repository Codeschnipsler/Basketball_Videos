"""Fisheye geometry for Insta360 dual-fisheye (left lens only).

Model: equidistant fisheye, lens circle centred in the left 1920x1920 half,
FOV 200 deg.  Camera coords: x right, y down, z forward (optical axis).
"""
import numpy as np
import cv2

SRC = 1920            # left lens square size in the 4K file
CX = CY = SRC / 2.0
FOV = np.deg2rad(200.0)
RAD = SRC / 2.0       # radius of FOV/2 in px


def rays_to_fisheye(x, y, z, scale=1.0):
    """3D ray dirs (camera coords) -> fisheye pixel coords (float32 maps)."""
    n = np.sqrt(x * x + y * y + z * z)
    theta = np.arccos(np.clip(z / n, -1, 1))
    phi = np.arctan2(y, x)
    r = theta / (FOV / 2) * RAD
    mx = (CX + r * np.cos(phi)) * scale
    my = (CY + r * np.sin(phi)) * scale
    return mx.astype(np.float32), my.astype(np.float32)


def yawpitch_to_ray(yaw, pitch):
    """yaw right-positive, pitch up-positive (radians) -> camera ray."""
    x = np.cos(pitch) * np.sin(yaw)
    y = -np.sin(pitch)
    z = np.cos(pitch) * np.cos(yaw)
    return x, y, z


# ---- panorama (equirectangular) used for analysis -------------------------
PAN_W, PAN_H = 2400, 760              # 0.0833 deg / px horizontally
PAN_HFOV = np.deg2rad(200.0)
PAN_TOP = np.deg2rad(20.0)            # pitch at top row
PAN_DEG_PX = np.rad2deg(PAN_HFOV) / PAN_W


def pan_px_to_yawpitch(u, v):
    yaw = (u / PAN_W - 0.5) * PAN_HFOV
    pitch = PAN_TOP - v * (PAN_HFOV / PAN_W)
    return yaw, pitch


def yawpitch_to_pan_px(yaw, pitch):
    u = (yaw / PAN_HFOV + 0.5) * PAN_W
    v = (PAN_TOP - pitch) / (PAN_HFOV / PAN_W)
    return u, v


def pan_maps(scale=1.0):
    u, v = np.meshgrid(np.arange(PAN_W) + 0.5, np.arange(PAN_H) + 0.5)
    yaw, pitch = pan_px_to_yawpitch(u, v)
    return rays_to_fisheye(*yawpitch_to_ray(yaw, pitch), scale=scale)


# ---- virtual perspective camera -------------------------------------------
def persp_maps(yaw, pitch, hfov, W=1920, H=1080, scale=1.0):
    f = (W / 2) / np.tan(hfov / 2)
    u, v = np.meshgrid(np.arange(W) - W / 2 + 0.5, np.arange(H) - H / 2 + 0.5)
    x, y, z = u, v, np.full_like(u, f)
    # pitch (rotate about x), then yaw (rotate about y); keeps horizon level
    cp, sp = np.cos(pitch), np.sin(pitch)
    y2 = y * cp - z * sp
    z2 = y * sp + z * cp
    cy, sy = np.cos(yaw), np.sin(yaw)
    x3 = x * cy + z2 * sy
    z3 = -x * sy + z2 * cy
    return rays_to_fisheye(x3, y2, z3, scale=scale)
