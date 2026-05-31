package com.mcclient;

/**
 * 击退管理器 - 管理玩家被攻击时的击退效果
 */
public class KnockbackManager {
    private static KnockbackManager instance;
    
    // 横向击退倍率（1.0 = 正常击退）
    private double horizontalKnockback = 1.0;
    
    // 纵向击退倍率（1.0 = 正常击退）
    private double verticalKnockback = 1.0;
    
    // 击退倍率的最小和最大值
    private static final double MIN_KNOCKBACK = 0.0;
    private static final double MAX_KNOCKBACK = 3.0;
    
    private KnockbackManager() {}
    
    public static KnockbackManager getInstance() {
        if (instance == null) {
            instance = new KnockbackManager();
        }
        return instance;
    }
    
    /**
     * 设置横向击退倍率
     */
    public void setHorizontalKnockback(double value) {
        this.horizontalKnockback = Math.max(MIN_KNOCKBACK, Math.min(MAX_KNOCKBACK, value));
        Mcclient.LOGGER.info("横向击退设置为: {}x", String.format("%.2f", horizontalKnockback));
    }
    
    /**
     * 设置纵向击退倍率
     */
    public void setVerticalKnockback(double value) {
        this.verticalKnockback = Math.max(MIN_KNOCKBACK, Math.min(MAX_KNOCKBACK, value));
        Mcclient.LOGGER.info("纵向击退设置为: {}x", String.format("%.2f", verticalKnockback));
    }
    
    /**
     * 获取横向击退倍率
     */
    public double getHorizontalKnockback() {
        return horizontalKnockback;
    }
    
    /**
     * 获取纵向击退倍率
     */
    public double getVerticalKnockback() {
        return verticalKnockback;
    }
    
    /**
     * 应用横向击退
     */
    public double applyHorizontalKnockback(double original) {
        return original * horizontalKnockback;
    }
    
    /**
     * 应用纵向击退
     */
    public double applyVerticalKnockback(double original) {
        return original * verticalKnockback;
    }
    
    /**
     * 重置击退设置
     */
    public void reset() {
        horizontalKnockback = 1.0;
        verticalKnockback = 1.0;
        Mcclient.LOGGER.info("击退设置已重置");
    }
    
    /**
     * 获取横向击退格式化文本
     */
    public String getFormattedHorizontal() {
        return String.format("%.2fx", horizontalKnockback);
    }
    
    /**
     * 获取纵向击退格式化文本
     */
    public String getFormattedVertical() {
        return String.format("%.2fx", verticalKnockback);
    }
}

