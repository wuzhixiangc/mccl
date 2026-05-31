package com.mcclient.compute;

public record EntitySnapshot(
    int id,
    int type,
    Vec3d position,
    String uuid,
    String name,
    boolean dead,
    boolean player,
    boolean crystal
) {
}
