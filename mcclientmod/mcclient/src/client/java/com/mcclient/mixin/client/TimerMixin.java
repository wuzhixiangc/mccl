package com.mcclient.mixin.client;

import com.mcclient.SpeedManager;
import it.unimi.dsi.fastutil.floats.FloatUnaryOperator;
import net.minecraft.client.DeltaTracker;
import org.spongepowered.asm.mixin.Final;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Shadow;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

@Mixin(DeltaTracker.Timer.class)
public class TimerMixin {

    @Shadow private float deltaTicks;
    @Shadow private float deltaTickResidual;
    @Shadow private long lastMs;
    @Shadow @Final private float msPerTick;
    @Shadow @Final private FloatUnaryOperator targetMsptProvider;

    @Inject(method = "advanceGameTime", at = @At("HEAD"), cancellable = true)
    private void onAdvanceGameTime(long currentTime, CallbackInfoReturnable<Integer> cir) {
        SpeedManager manager = SpeedManager.getInstance();
        if (!manager.isTimerActive()) return;

        float timer = (float) manager.getTimerSpeed();
        float effectiveMspt = this.targetMsptProvider.apply(this.msPerTick);

        this.deltaTicks = (float)(currentTime - this.lastMs) / effectiveMspt * timer;
        this.lastMs = currentTime;
        this.deltaTickResidual += this.deltaTicks;

        int ticks = (int) this.deltaTickResidual;
        this.deltaTickResidual -= (float) ticks;

        cir.setReturnValue(ticks);
    }
}
