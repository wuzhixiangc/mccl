package com.mcclient.mixin.client;

import com.mcclient.KnockbackManager;
import com.mcclient.Mcclient;
import net.minecraft.client.Minecraft;
import net.minecraft.world.entity.LivingEntity;
import net.minecraft.world.entity.player.Player;
import net.minecraft.world.phys.Vec3;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfo;

/**
 * 击退控制 Mixin
 * 修改玩家被攻击时的击退效果
 */
@Mixin(LivingEntity.class)
public class KnockbackMixin {
    
    /**
     * 在 knockback 方法执行后修改最终速度
     * 这样可以同时控制横向和纵向击退
     */
    @Inject(method = "knockback", at = @At("TAIL"))
    private void modifyKnockback(double strength, double x, double z, CallbackInfo ci) {
        LivingEntity entity = (LivingEntity)(Object)this;
        
        // 只对客户端玩家应用
        if (entity.level().isClientSide() && entity instanceof Player) {
            Minecraft client = Minecraft.getInstance();
            if (entity == client.player) {
                KnockbackManager manager = KnockbackManager.getInstance();
                Vec3 velocity = entity.getDeltaMovement();
                
                // 获取倍率
                double hMultiplier = manager.getHorizontalKnockback();
                double vMultiplier = manager.getVerticalKnockback();
                
                // 如果倍率不是 1.0，应用修改
                if (hMultiplier != 1.0 || vMultiplier != 1.0) {
                    // 计算新的速度
                    double newX = velocity.x * hMultiplier;
                    double newY = velocity.y * vMultiplier;
                    double newZ = velocity.z * hMultiplier;
                    
                    // 应用新速度
                    entity.setDeltaMovement(newX, newY, newZ);
                    
                    // 记录日志（调试用）
                    Mcclient.LOGGER.info("击退修改 - 倍率: H{}x V{}x | 原速度: ({}, {}, {}) -> 新速度: ({}, {}, {})",
                        String.format("%.2f", hMultiplier),
                        String.format("%.2f", vMultiplier),
                        String.format("%.2f", velocity.x),
                        String.format("%.2f", velocity.y),
                        String.format("%.2f", velocity.z),
                        String.format("%.2f", newX),
                        String.format("%.2f", newY),
                        String.format("%.2f", newZ)
                    );
                }
            }
        }
    }
}
