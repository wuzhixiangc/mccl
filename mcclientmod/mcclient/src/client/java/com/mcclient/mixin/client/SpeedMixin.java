package com.mcclient.mixin.client;

import com.mcclient.MacePvpManager;
import com.mcclient.SpeedManager;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.resources.Identifier;
import net.minecraft.world.entity.ai.attributes.AttributeInstance;
import net.minecraft.world.entity.ai.attributes.AttributeModifier;
import net.minecraft.world.entity.ai.attributes.Attributes;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LocalPlayer.class)
public class SpeedMixin {

    @Unique
    private static final Identifier SPEED_MODIFIER_ID =
        Identifier.fromNamespaceAndPath("mcclient", "speed_boost");

    @Unique
    private double prevTickX;
    @Unique
    private double prevTickZ;

    @Inject(method = "tick", at = @At("HEAD"))
    private void onTickHead(CallbackInfo ci) {
        LocalPlayer player = (LocalPlayer) (Object) this;
        SpeedManager manager = SpeedManager.getInstance();

        prevTickX = player.getX();
        prevTickZ = player.getZ();

        AttributeInstance speedAttr = player.getAttribute(Attributes.MOVEMENT_SPEED);

        if (speedAttr != null) {
            speedAttr.removeModifier(SPEED_MODIFIER_ID);
        }

        if (!manager.isEnabled() || MacePvpManager.getInstance().isMovementOverrideActive()) return;

        switch (manager.getMode()) {
            case ATTRIBUTE -> {
                if (speedAttr != null && manager.getRawSpeedMultiplier() != 1.0) {
                    speedAttr.addTransientModifier(new AttributeModifier(
                        SPEED_MODIFIER_ID,
                        manager.getRawSpeedMultiplier() - 1.0,
                        AttributeModifier.Operation.ADD_MULTIPLIED_BASE
                    ));
                }
            }
            case STRAFE -> {
                if (manager.isBhopEnabled()) {
                    handleBhop(player);
                }
            }
            default -> {}
        }
    }

    @Inject(method = "tick", at = @At("TAIL"))
    private void onTickTail(CallbackInfo ci) {
        LocalPlayer player = (LocalPlayer) (Object) this;
        SpeedManager manager = SpeedManager.getInstance();
        if (!manager.isEnabled() || MacePvpManager.getInstance().isMovementOverrideActive()) return;

        if (manager.getMode() == SpeedManager.SpeedMode.DIRECT) {
            handleDirectTail(player, manager);
        }
    }

    @Unique
    private void handleBhop(LocalPlayer player) {
        if (!player.input.hasForwardImpulse()) return;

        player.setSprinting(true);

        if (player.onGround()) {
            Vec3 current = player.getDeltaMovement();
            player.setDeltaMovement(current.x, 0.42, current.z);
        }
    }

    @Unique
    private void handleDirectTail(LocalPlayer player, SpeedManager manager) {
        if (manager.isDirectFlyEnabled() && player.input.keyPresses.jump()) {
            Vec3 current = player.getDeltaMovement();
            player.setDeltaMovement(current.x, Math.max(current.y, manager.getDirectFlyVelocity()), current.z);
            player.hurtMarked = true;
        }
        if (manager.isDirectDownFlyEnabled() && player.input.keyPresses.shift()) {
            Vec3 current = player.getDeltaMovement();
            player.setDeltaMovement(current.x, Math.min(current.y, -manager.getDirectFlyVelocity()), current.z);
            player.hurtMarked = true;
        }

        if (manager.getRawSpeedMultiplier() <= 1.0) return;

        double movedX = player.getX() - prevTickX;
        double movedZ = player.getZ() - prevTickZ;

        if (movedX == 0 && movedZ == 0) return;

        double boost = manager.getRawSpeedMultiplier() - 1.0;
        player.setPos(
            player.getX() + movedX * boost,
            player.getY(),
            player.getZ() + movedZ * boost
        );
    }
}
