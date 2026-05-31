package com.mcclient.mixin.client;

import net.minecraft.client.player.LocalPlayer;
import net.minecraft.client.renderer.ScreenEffectRenderer;
import net.minecraft.world.effect.MobEffects;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Redirect;

@Mixin(ScreenEffectRenderer.class)
public class FireOverlayMixin {

    @Redirect(
        method = "renderScreenEffect",
        at = @At(
            value = "INVOKE",
            target = "Lnet/minecraft/client/player/LocalPlayer;isOnFire()Z"
        )
    )
    private boolean mcclient$hideFireOverlayWhenResistant(LocalPlayer player) {
        if (player.hasEffect(MobEffects.FIRE_RESISTANCE)) {
            return false;
        }
        return player.isOnFire();
    }
}
