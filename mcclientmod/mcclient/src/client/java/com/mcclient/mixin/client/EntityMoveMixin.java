package com.mcclient.mixin.client;

import com.mcclient.MacePvpManager;
import com.mcclient.SpeedManager;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.ModifyVariable;

@Mixin(Entity.class)
public class EntityMoveMixin {

    @ModifyVariable(method = "move", at = @At("HEAD"), argsOnly = true, ordinal = 0)
    private Vec3 modifyStrafeMovement(Vec3 movement) {
        if (!((Object) this instanceof LocalPlayer player)) return movement;

        SpeedManager manager = SpeedManager.getInstance();
        if (!manager.isStrafeActive() || MacePvpManager.getInstance().isMovementOverrideActive()) return movement;

        if (player.isInWater() || player.isInLava() || player.isFallFlying() || player.getVehicle() != null) {
            return movement;
        }

        double factor = manager.getStrafeSpeed();
        if (factor <= 1.001) return movement;

        return new Vec3(movement.x * factor, movement.y, movement.z * factor);
    }
}
