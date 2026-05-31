package com.mcclient;

public class OptionsManager {
    private static OptionsManager instance;

    private boolean fullbright = false;
    private boolean noFovEffect = false;

    public static OptionsManager getInstance() {
        if (instance == null) instance = new OptionsManager();
        return instance;
    }

    public boolean isFullbright() {
        return fullbright;
    }

    public void toggleFullbright() {
        fullbright = !fullbright;
    }

    public boolean isNoFovEffect() {
        return noFovEffect;
    }

    public void toggleNoFovEffect() {
        noFovEffect = !noFovEffect;
    }

    public String getFormattedStatus() {
        StringBuilder sb = new StringBuilder();
        sb.append(fullbright ? "全亮§a开" : "全亮§c关");
        sb.append(" ");
        sb.append(noFovEffect ? "锁FOV§a开" : "锁FOV§c关");
        return sb.toString();
    }
}
