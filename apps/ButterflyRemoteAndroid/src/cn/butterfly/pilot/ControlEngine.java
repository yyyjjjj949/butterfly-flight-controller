package cn.butterfly.pilot;

import java.util.ArrayDeque;

/** Pure Java control gate, driven by the native main thread and monotonic clock. */
public final class ControlEngine {
    public static final long UI_TIMEOUT_MS = 500;
    private boolean ready, armed;
    private long lastInput;
    private int throttle, amplitude = 100, roll = 100, pitch = 100;
    private int throttleLimit = 140; // 70% of the original 0..200 channel.
    private double rate = 0.60, expo = 0.30;
    private boolean reverseRoll, reversePitch;
    private final ArrayDeque<Integer> trims = new ArrayDeque<>();
    private String stopReason = "尚未连接";
    public void connect(long now) { ready = true; stop("连接后等待解锁"); lastInput = now; }
    public void disconnect() { ready = false; stop("蓝牙已断开"); }
    public boolean isReady() { return ready; }
    public boolean isArmed() { return armed; }
    public String stopReason() { return stopReason; }
    public int throttleLimit() { return throttleLimit; }
    public int trimQueueSize() { return trims.size(); }

    public void controls(int thr, int amp, int rol, int pit, long receivedAt) {
        if (receivedAt < lastInput) return; // Drop input queued before a newer snapshot.
        lastInput = receivedAt;
        throttle = clamp(thr, 0, 200);
        amplitude = clamp(amp, 0, 200);
        roll = clamp(rol, 0, 200);
        pitch = clamp(pit, 0, 200);
    }
    public boolean arm(long now) {
        if (!ready || armed || throttle != 0 || now - lastInput > UI_TIMEOUT_MS || now < lastInput) return false;
        armed = true; trims.clear(); stopReason = ""; return true;
    }
    public void stop(String reason) {
        armed = false; throttle = 0; amplitude = 100; roll = pitch = 100;
        trims.clear(); stopReason = reason;
    }
    public boolean expire(long now) {
        if (armed && (now - lastInput > UI_TIMEOUT_MS || now < lastInput)) {
            stop("界面心跳超时，已停止"); return true;
        }
        return false;
    }
    /** Configuration changes are rejected while armed, not silently applied mid-flight. */
    public boolean configure(int limit, double directionalRate, double curve, boolean rollReverse, boolean pitchReverse) {
        if (armed || limit < 102 || limit > 200 || !Double.isFinite(directionalRate)
                || !Double.isFinite(curve) || directionalRate < 0.10 || directionalRate > 1
                || curve < 0 || curve > 0.80) return false;
        throttleLimit = limit; rate = directionalRate; expo = curve;
        reverseRoll = rollReverse; reversePitch = pitchReverse; return true;
    }
    /** A trim is a one-frame pulse; it is never repeated after an uncertain write. */
    public boolean trim(int index) {
        if (!ready || armed || index < 0 || index > 3 || trims.size() >= 8) return false;
        trims.add(index); return true;
    }
    public byte[] nextFrame(long now) {
        expire(now);
        if (!ready) return null;
        if (!armed) return ProtocolCodec.encode(0, 100, 100, 100, trims.isEmpty() ? -1 : trims.remove());
        return ProtocolCodec.encode(Math.min(throttle, throttleLimit), amplitude,
                shape(roll, reverseRoll), shape(pitch, reversePitch), -1);
    }
    private int shape(int value, boolean reverse) {
        double x = (value - 100) / 100.0;
        double shaped = ((1 - expo) * x + expo * x * x * x) * rate;
        if (reverse) shaped = -shaped;
        return clamp((int)Math.round(100 + shaped * 100), 0, 200);
    }
    private static int clamp(int value, int min, int max) { return Math.min(max, Math.max(min, value)); }
}