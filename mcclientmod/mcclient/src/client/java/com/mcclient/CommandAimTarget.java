package com.mcclient;

import net.minecraft.client.Minecraft;
import net.minecraft.core.BlockPos;
import net.minecraft.core.Direction;
import net.minecraft.world.entity.EntitySelector;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.ClipContext;
import net.minecraft.world.phys.AABB;
import net.minecraft.world.phys.BlockHitResult;
import net.minecraft.world.phys.HitResult;
import net.minecraft.world.phys.Vec3;

import java.util.Comparator;
import java.util.Optional;

public record CommandAimTarget(double x, double y, double z, int blockX, int blockY, int blockZ, int face, int entityId) {
    private static final double MAX_AIM_DISTANCE = 600.0;

    public static CommandAimTarget resolve() {
        Minecraft client = Minecraft.getInstance();
        if (client.player == null) {
            return new CommandAimTarget(0.0, 0.0, 0.0, 0, 0, 0, Direction.UP.ordinal(), -1);
        }
        Vec3 eye = client.player.getEyePosition();
        Vec3 look = client.player.getLookAngle();
        Vec3 end = eye.add(look.scale(MAX_AIM_DISTANCE));
        BlockHitResult blockHit = null;
        double maxDistance = MAX_AIM_DISTANCE;
        if (client.level != null) {
            blockHit = client.level.clip(new ClipContext(
                eye,
                end,
                ClipContext.Block.OUTLINE,
                ClipContext.Fluid.NONE,
                client.player
            ));
            if (blockHit.getType() != HitResult.Type.MISS) {
                maxDistance = eye.distanceTo(blockHit.getLocation());
            }
            Optional<EntityAimHit> entityHit = findEntityHit(client, eye, look, maxDistance);
            if (entityHit.isPresent()) {
                Entity entity = entityHit.get().entity();
                Vec3 pos = entity.position();
                return new CommandAimTarget(pos.x, pos.y + entity.getBbHeight() * 0.5, pos.z, entity.blockPosition().getX(), entity.blockPosition().getY(), entity.blockPosition().getZ(), Direction.UP.ordinal(), entity.getId());
            }
        }
        if (blockHit != null && blockHit.getType() != HitResult.Type.MISS) {
            BlockPos pos = blockHit.getBlockPos();
            Vec3 location = blockHit.getLocation();
            return new CommandAimTarget(location.x, location.y, location.z, pos.getX(), pos.getY(), pos.getZ(), blockHit.getDirection().ordinal(), -1);
        }
        Vec3 target = end;
        BlockPos blockPos = BlockPos.containing(target);
        return new CommandAimTarget(target.x, target.y, target.z, blockPos.getX(), blockPos.getY(), blockPos.getZ(), Direction.UP.ordinal(), -1);
    }

    private static Optional<EntityAimHit> findEntityHit(Minecraft client, Vec3 eye, Vec3 look, double maxDistance) {
        Vec3 end = eye.add(look.scale(maxDistance));
        AABB searchBox = client.player.getBoundingBox().expandTowards(look.scale(maxDistance)).inflate(1.0);
        return client.player.level().getEntitiesOfClass(Entity.class, searchBox,
                entity -> entity != client.player && entity.isAlive() && !entity.isSpectator() && EntitySelector.CAN_BE_PICKED.test(entity))
            .stream()
            .map(entity -> hitEntity(entity, eye, end))
            .flatMap(Optional::stream)
            .min(Comparator.comparingDouble(EntityAimHit::distanceSqr));
    }

    private static Optional<EntityAimHit> hitEntity(Entity entity, Vec3 eye, Vec3 end) {
        AABB box = entity.getBoundingBox().inflate(entity.getPickRadius());
        Optional<Vec3> hit = box.clip(eye, end);
        return hit.map(vec -> new EntityAimHit(entity, eye.distanceToSqr(vec)));
    }

    private record EntityAimHit(Entity entity, double distanceSqr) {
    }
}
