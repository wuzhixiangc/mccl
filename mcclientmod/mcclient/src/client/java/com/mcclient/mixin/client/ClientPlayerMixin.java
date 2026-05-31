package com.mcclient.mixin.client;

import com.mcclient.GravityManager;
import com.mcclient.MacePvpManager;
import com.mcclient.SelfThrowManager;
import net.minecraft.client.player.LocalPlayer;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * 客户端玩家 Mixin - 修改重力
 */
@Mixin(LocalPlayer.class)
public class ClientPlayerMixin {
    
    @Inject(method = "tick", at = @At("TAIL"))
    private void onTick(CallbackInfo ci) {
        LocalPlayer player = (LocalPlayer)(Object)this;
        GravityManager manager = GravityManager.getInstance();
        SelfThrowManager throwManager = SelfThrowManager.getInstance();
        
        if (!throwManager.isActive() && !MacePvpManager.getInstance().isGravityOverrideActive() && manager.isEnabled()) {
            double multiplier = manager.getGravityMultiplier();
            if (multiplier != 1.0 && !player.onGround()) {
                Vec3 velocity = player.getDeltaMovement();
                
                // 只修改 Y 轴速度（重力方向）
                if (velocity.y < 0) { // 只在下落时应用
                    double newY = velocity.y * multiplier;
                    player.setDeltaMovement(velocity.x, newY, velocity.z);
                }
            }
        }

        throwManager.applyPhysics(player);
    }
}

