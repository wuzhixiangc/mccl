package com.mcclient.mixin.client;

import com.mcclient.FreecamManager;
import net.minecraft.client.Camera;
import net.minecraft.world.entity.Entity;
import net.minecraft.world.level.Level;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(Camera.class)
public abstract class FreecamCameraMixin {

    @Shadow
    protected abstract void setPosition(double x, double y, double z);

    @Shadow
    protected abstract void setRotation(float yRot, float xRot);

    @Inject(method = "setup", at = @At("TAIL"))
    private void onSetupTail(Level level, Entity entity, boolean detached, boolean mirrored, float partialTick, CallbackInfo ci) {
        FreecamManager fm = FreecamManager.getInstance();
        if (fm.isEnabled()) {
            setPosition(
                fm.getInterpolatedX(partialTick),
                fm.getInterpolatedY(partialTick),
                fm.getInterpolatedZ(partialTick)
            );
            setRotation(
                fm.getInterpolatedYaw(partialTick),
                fm.getInterpolatedPitch(partialTick)
            );
        }
    }

    /**
     * Report camera as "detached" during freecam so the player entity
     * is rendered at its original position (like third-person view).
     */
    @Inject(method = "isDetached", at = @At("HEAD"), cancellable = true)
    private void onIsDetached(CallbackInfoReturnable<Boolean> cir) {
        if (FreecamManager.getInstance().isEnabled()) {
            cir.setReturnValue(true);
        }
    }
}
