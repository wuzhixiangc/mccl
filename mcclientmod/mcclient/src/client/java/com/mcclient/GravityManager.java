package com.mcclient;

/**
 * 重力管理器 - 单例模式
 */
public class GravityManager {
    private static GravityManager instance;
    
    private double gravityMultiplier = 1.0;
    private boolean enabled = true;
    
    private static final double MIN_GRAVITY = 0.0;
    private static final double MAX_GRAVITY = 5.0;
    private static final double STEP = 0.1;
    
    private GravityManager() {}
    
    public static GravityManager getInstance() {
        if (instance == null) {
            instance = new GravityManager();
        }
        return instance;
    }
    
    public void increaseGravity() {
        if (gravityMultiplier < MAX_GRAVITY) {
            gravityMultiplier = Math.min(MAX_GRAVITY, gravityMultiplier + STEP);
            Mcclient.LOGGER.info("重力增加到: {}x", String.format("%.1f", gravityMultiplier));
        }
    }
    
    public void decreaseGravity() {
        if (gravityMultiplier > MIN_GRAVITY) {
            gravityMultiplier = Math.max(MIN_GRAVITY, gravityMultiplier - STEP);
            Mcclient.LOGGER.info("重力减小到: {}x", String.format("%.1f", gravityMultiplier));
        }
    }
    
    public void setGravityMultiplier(double value) {
        this.gravityMultiplier = Math.max(MIN_GRAVITY, Math.min(MAX_GRAVITY, value));
        Mcclient.LOGGER.info("重力设置为: {}x", String.format("%.1f", gravityMultiplier));
    }
    
    public void resetGravity() {
        gravityMultiplier = 1.0;
        Mcclient.LOGGER.info("重力重置到正常值");
    }
    
    public void toggleEnabled() {
        enabled = !enabled;
        Mcclient.LOGGER.info("重力控制 {}", enabled ? "启用" : "禁用");
    }
    
    public double getGravityMultiplier() {
        return enabled ? gravityMultiplier : 1.0;
    }
    
    public boolean isEnabled() {
        return enabled;
    }
    
    public String getFormattedGravity() {
        return String.format("%.1fx", gravityMultiplier);
    }
}

