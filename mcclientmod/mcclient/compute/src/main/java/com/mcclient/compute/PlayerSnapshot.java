package com.mcclient.compute;

public record PlayerSnapshot(Vec3d position, Vec3d rotation, boolean onGround, float health, int selectedSlot) {
}
