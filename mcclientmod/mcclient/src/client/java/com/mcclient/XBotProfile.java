package com.mcclient;

public class XBotProfile {
    public enum State {
        STARTING,
        CONNECTING,
        ONLINE,
        OFFLINE,
        FAILED
    }

    private final String name;
    private final int port;
    private Process process;
    private State state = State.STARTING;
    private String lastMessage = "准备启动";

    public XBotProfile(String name, int port) {
        this.name = name;
        this.port = port;
    }

    public String name() {
        return name;
    }

    public int port() {
        return port;
    }

    public Process process() {
        return process;
    }

    public void setProcess(Process process) {
        this.process = process;
    }

    public State state() {
        return state;
    }

    public void setState(State state) {
        this.state = state;
    }

    public String lastMessage() {
        return lastMessage;
    }

    public void setLastMessage(String lastMessage) {
        this.lastMessage = lastMessage;
    }

    public String summary() {
        return "§e" + name + " §7" + state + " port=" + port + " §f" + lastMessage;
    }
}
