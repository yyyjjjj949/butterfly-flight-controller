package cn.butterfly.pilot;

import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Kang_BLE in the verified COM9 MicroPython image, not the binary BLE prototype. */
public final class ProtocolCodec {
    public static final String SERVICE = "6e400001-b5a3-f393-e0a9-e50e24dcca9e";
    public static final String RX = "6e400002-b5a3-f393-e0a9-e50e24dcca9e";
    public static final String TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e";
    private static final Pattern STATUS = Pattern.compile("^([0-9]{1,3}(?:\\.[0-9]+)?)%,(-?[0-9]+(?:\\.[0-9]+)?),(-?[0-9]+(?:\\.[0-9]+)?),(-?[0-9]+(?:\\.[0-9]+)?)$");
    private ProtocolCodec() {}

    /** trim index: -1 none; 0 left+, 1 left-, 2 right+, 3 right-. */
    public static byte[] encode(int throttle, int amplitude, int roll, int pitch, int trim) {
        check(throttle); check(amplitude); check(roll); check(pitch);
        if (trim < -1 || trim > 3) throw new IllegalArgumentException("invalid trim");
        StringBuilder flags = new StringBuilder("000000");
        if (trim >= 0) flags.setCharAt(trim, '1');
        String text = String.format(Locale.ROOT, "%03d%03d%03d%03d%s\r\n", amplitude, throttle, roll, pitch, flags);
        return text.getBytes(StandardCharsets.US_ASCII);
    }
    public static byte[] neutral() { return encode(0, 100, 100, 100, -1); }
    private static void check(int value) {
        if (value < 0 || value > 200) throw new IllegalArgumentException("channel outside 0..200");
    }
    public static int throttle(byte[] frame) {
        if (frame.length != 20) throw new IllegalArgumentException("invalid frame length");
        return Integer.parseInt(new String(frame, 3, 3, StandardCharsets.US_ASCII));
    }
    public static final class Telemetry {
        public final double batteryPercent;
        public final String raw;
        // These three board fields are deliberately not labelled as attitude or height.
        public final String[] reserved;
        private Telemetry(double battery, String raw, String[] reserved) {
            this.batteryPercent = battery; this.raw = raw; this.reserved = reserved;
        }
    }
    public static Telemetry parseStatus(byte[] bytes) {
        if (bytes == null || bytes.length > 128) return null;
        String text = new String(bytes, StandardCharsets.US_ASCII).trim();
        Matcher match = STATUS.matcher(text);
        if (!match.matches()) return null;
        double battery = Double.parseDouble(match.group(1));
        if (battery < 0 || battery > 100) return null;
        return new Telemetry(battery, text, new String[]{match.group(2), match.group(3), match.group(4)});
    }
}