import java.lang.reflect.*;
import java.nio.file.*;
import java.util.regex.*;
public class HintTest {
    public static void main(String[] a) throws Exception {
        Class<?> k = Class.forName("com.syndict.kewen.Kewen");
        Field f = k.getDeclaredField("accentOpts"); f.setAccessible(true);
        int[] opts = (int[]) f.get(null);
        Method h = k.getDeclaredMethod("hideHint", String.class); h.setAccessible(true);
        String json = new String(Files.readAllBytes(Paths.get(a[0])), "UTF-8");
        Matcher m = Pattern.compile("\\{\"s\": (\\d), \"p\": (\\d), \"r\": (\\d), \"labels\": \"([^\"]*)\", \"zh\": (true|false), \"ng\": (true|false)\\}").matcher(json);
        int n = 0, bad = 0;
        while (m.find()) {
            n++;
            java.util.Arrays.fill(opts, 0);
            opts['s'] = Integer.parseInt(m.group(1)); opts['p'] = Integer.parseInt(m.group(2)); opts['r'] = Integer.parseInt(m.group(3));
            boolean zh = Boolean.parseBoolean(m.group(5)), ng = Boolean.parseBoolean(m.group(6));
            StringBuilder shown = new StringBuilder();
            boolean ok = true;
            for (String s : new String[]{"zh", "ch", "sh", "ng"}) {
                boolean vis = !(Boolean) h.invoke(null, s);
                if (vis) shown.append(s).append(' ');
                if (vis != (s.equals("ng") ? ng : zh)) ok = false;
            }
            // 長按字（數字、符號）永遠要畫
            for (String s : new String[]{"1", "4", "+", "\"", "@"}) if ((Boolean) h.invoke(null, s)) ok = false;
            if (!ok) bad++;
            System.out.printf("%s s=%s p=%s r=%s  %-38s 小字：%s%n", ok ? "OK  " : "FAIL", m.group(1), m.group(2), m.group(3), m.group(4), shown.length() == 0 ? "（無）" : shown);
        }
        System.out.println(n + " 組，失敗 " + bad);
        if (n != 24 || bad > 0) System.exit(1);
    }
}
