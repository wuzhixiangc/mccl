package com.mcclient.mixin.client;

import com.mcclient.OptionsManager;
import com.mojang.blaze3d.systems.RenderSystem;
import com.mojang.blaze3d.textures.GpuTexture;
import net.minecraft.client.renderer.LightTexture;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

@Mixin(LightTexture.class)
public class FullbrightMixin {

    @Shadow
    @Final
    private GpuTexture texture;

    @Inject(method = "updateLightTexture", at = @At("TAIL"))
    private void onUpdateLightTextureTail(float partialTick, CallbackInfo ci) {
        if (OptionsManager.getInstance().isFullbright()) {
            RenderSystem.getDevice().createCommandEncoder()
                .clearColorTexture(this.texture, -1);
        }
    }
}
