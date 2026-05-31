package com.mcclient.compute;

public record PlannedAction(String kind, BlockPos3 block, int entityId, Vec3d target, double score, String reason) {
    public static PlannedAction none(String reason) {
        return new PlannedAction("none", null, -1, null, 0.0, reason);
    }

    public static PlannedAction attackEntity(int entityId, double score, String reason) {
        return new PlannedAction("attack_entity", null, entityId, null, score, reason);
    }

    public static PlannedAction moveTo(Vec3d target, double score, String reason) {
        return new PlannedAction("move_to", null, -1, target, score, reason);
    }
}
