package com.mcclient.mixin.client;

import com.mcclient.FreecamManager;
import net.minecraft.client.renderer.SectionOcclusionGraph;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

@Mixin(SectionOcclusionGraph.class)
public class FreecamOcclusionMixin {

    @Shadow
    @Final
    private AtomicBoolean needsFrustumUpdate;

    @Shadow
    private Future<?> fullUpdateTask;

    @Unique
    private long lastSyncNano = 0;

    /**
     * Force frustum re-application every frame during freecam.
     * Without this, applyFrustum only runs when BFS completes or rotation changes >= 2 degrees,
     * causing stale visible-section lists when the camera moves without rotating.
     */
    @Inject(method = "consumeFrustumUpdate", at = @At("HEAD"), cancellable = true)
    private void forceFrustumDuringFreecam(CallbackInfoReturnable<Boolean> cir) {
        if (FreecamManager.getInstance().isEnabled()) {
            this.needsFrustumUpdate.set(false);
            cir.setReturnValue(true);
        }
    }

    /**
     * After a full BFS update is scheduled, wait for it synchronously during freecam
     * so the graph is up-to-date before frustum is applied. Throttled to max once per 100ms
     * to avoid excessive render thread blocking.
     */
    @Inject(method = "update", at = @At("TAIL"))
    private void syncBfsDuringFreecam(boolean smartCull, net.minecraft.client.Camera camera,
            net.minecraft.client.renderer.culling.Frustum frustum, java.util.List<?> list,
            it.unimi.dsi.fastutil.longs.LongOpenHashSet hashSet, CallbackInfo ci) {
        if (!FreecamManager.getInstance().isEnabled()) return;
        if (this.fullUpdateTask == null || this.fullUpdateTask.isDone()) return;

        long now = System.nanoTime();
        if (now - lastSyncNano < 100_000_000L) return; // throttle to once per 100ms

        try {
            this.fullUpdateTask.get(8, TimeUnit.MILLISECONDS);
            lastSyncNano = now;
        } catch (Exception ignored) {
        }
    }
}
