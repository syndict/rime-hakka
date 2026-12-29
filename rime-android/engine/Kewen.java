package com.syndict.kewen;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.Rect;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStreamReader;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 客文輸入法對 Trime 引擎的補充（patch_engine.sh 編成 dex 放進 APK，引擎原有代碼只加幾處 invoke-static 調這裏）。
 *
 * 1. drawLabel：鍵面主字可以用 \n 換行（腔調題目的兩行選項）；U+E000…U+E001 之間的字畫淡；
 *    開頭 U+E002 條件 U+E003（如 w1d0）：腔調設定全對上就在字上方畫紅點（腔調題的“目前選這個”）；
 *    U+E004＝聲母 n，泥來題選了 n 讀 l（d=1）就畫成 l。
 *    U+E005 條件 U+E006 讀音…：腔調題選項按用戶其他題的答案挑一版（gen.py accent_option_variants）。
 *    條件 !d／!a：網站有新詞表／新 App 就在字右上角畫紅點（設置頁“詞表更新”“軟件更新”）。
 * 5. 更新紅點：鍵盤畫出來時最多每 6 小時查一次網站 app.json、詞表 manifest.json（只下載清單、不傳任何資料），
 *    有新的就在頂欄 ⚙ 右上角、設置頁對應按鈕上畫紅點；本機更新後版本對上，紅點自動消失。
 *    drawSymbol：26 鍵 j q x／r 上的小字 zh ch sh／ng 按腔調藏（hideHint）。
 * 2. emoji 膚色：People 分頁另有 6 個隱藏分頁（頁籤名以 U+2060 開頭，排在最後），
 *    頁籤欄不顯示；底欄膚色鍵切過去；選過的膚色記住，之後點 👋 頁籤直接到那一頁。
 *    系統字體畫不出的 emoji 不列（dropMissingGlyphs）。
 * 3. 滑行輸入：在 26 鍵上按住滑過幾個字母鍵，鬆手時把經過的字母（有意的連寫兩次）送給 Rime，
 *    由 Lua（meihui_accent_processor）按用戶腔調挑一個合法音節。
 *    薪典極速客鍵（2026-12-20 起也猜）：一次一個音節，首尾鍵固定，見 strongK。
 *    zh ch sh ng 送成 j q x r（一鍵一字母），有意的連送兩次；Lua 照同一規則換算候選音節來比。
 *    中途的鍵要滑過鍵心才算，擦過隔壁排的鍵角不算。
 *
 * 4. toolCorners：頂欄按鈕底色只能四角一樣圓；corner_radius 寫負數時只圓一邊，
 *    兩個按鈕並排就拼成一整個膠囊（光標左右鍵）。
 *
 * 引擎類一律用反射取，不連引擎編譯（類名、欄名見 patch_engine.sh 的說明）。
 */
public final class Kewen {
    private Kewen() {}

    // ───────── 1. 主字換行、分段淡色 ─────────
    // U+E000…U+E001 之間的字畫淡一點（腔調題：問韻母時聲母淡、問聲母時韻母淡），記號本身不畫。
    private static final char FAINT_ON = '\uE000', FAINT_OFF = '\uE001';
    private static final char COND_ON = '\uE002', COND_OFF = '\uE003', INITIAL_N = '\uE004';
    // 腔調題選項按用戶其他題的答案換讀音（2026-12-21）：VAR_ON 條件 VAR_SEP 讀音 … VAR_ON VAR_SEP 默認，挑第一個條件對得上的
    private static final char VAR_ON = '\uE005', VAR_SEP = '\uE006';
    private static final float FAINT_ALPHA = 0.5f;
    private static Paint dotPaint;

    public static void drawLabel(Canvas c, String s, float x, float y, Paint p) {
        if (s == null || (s.indexOf('\n') < 0 && s.indexOf(FAINT_ON) < 0 && s.indexOf(COND_ON) < 0 && s.indexOf(INITIAL_N) < 0 && s.indexOf(VAR_ON) < 0)) {
            c.drawText(s, x, y, p);
            return;
        }
        boolean picked = false, badge = false;
        if (s.charAt(0) == COND_ON && s.indexOf(COND_OFF) > 0) {
            int e = s.indexOf(COND_OFF);
            String cond = s.substring(1, e);
            if (cond.startsWith("!")) {
                badge = true;
                picked = cond.equals("!d") ? dictNew() : appNew();
            } else {
                picked = accentMatches(cond);
            }
            s = s.substring(e + 1);
        }
        if (!s.isEmpty() && s.charAt(0) == VAR_ON) s = pickVariant(s);
        if (s.indexOf(INITIAL_N) >= 0) s = s.replace(INITIAL_N, accent('d') == 1 ? 'l' : 'n');
        String[] lines = s.split("\n");
        float lh = p.getTextSize() * 1.4f;
        float y0 = y - (lines.length - 1) * lh / 2f;
        for (int i = 0; i < lines.length; i++) drawLine(c, lines[i], x, y0 + i * lh, p);
        if (picked) {   // 紅點：網站 --red（深色主題用深色版），字是淺色就當深色主題
            if (dotPaint == null) {
                dotPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
                dotPaint.setStyle(Paint.Style.FILL);
            }
            int tc = p.getColor();
            boolean dark = ((tc >> 16 & 0xff) + (tc >> 8 & 0xff) + (tc & 0xff)) > 3 * 128;
            dotPaint.setColor(dark ? 0xFFD2584A : 0xFFC44536);
            float r = p.getTextSize() * 0.17f;
            if (badge) {   // 更新提示：字的右上角
                float w = p.measureText(lines[0]);
                c.drawCircle(x + w / 2f + r * 1.8f, y0 - p.getTextSize() * 0.8f, r, dotPaint);
            } else {       // 腔調題目前選的：讀音上方
                c.drawCircle(x, y0 - p.getTextSize() * 1.05f - r, r, dotPaint);
            }
        }
    }

    private static String pickVariant(String s) {
        String last = "";
        for (String part : s.substring(1).split(String.valueOf(VAR_ON), -1)) {
            int e = part.indexOf(VAR_SEP);
            if (e < 0) continue;
            last = part.substring(e + 1);
            if (e == 0 || accentMatches(part.substring(0, e))) return last;
        }
        return last;
    }

    /** "w1d0"：每對（設定鍵、值）都和 meihui_accent.txt 一樣（沒寫的當 0）。 */
    private static boolean accentMatches(String cond) {
        for (int i = 0; i + 1 < cond.length(); i += 2) {
            if (accent(cond.charAt(i)) != cond.charAt(i + 1) - '0') return false;
        }
        return cond.length() >= 2;
    }

    private static void drawLine(Canvas c, String s, float x, float y, Paint p) {
        if (s.indexOf(FAINT_ON) < 0) {
            c.drawText(s, x, y, p);
            return;
        }
        String plain = s.replace(String.valueOf(FAINT_ON), "").replace(String.valueOf(FAINT_OFF), "");
        float w = p.measureText(plain);
        Paint.Align align = p.getTextAlign();
        float left = align == Paint.Align.CENTER ? x - w / 2f : align == Paint.Align.RIGHT ? x - w : x;
        int alpha = p.getAlpha();
        p.setTextAlign(Paint.Align.LEFT);
        try {
            boolean faint = false;
            StringBuilder seg = new StringBuilder();
            for (int i = 0; i <= s.length(); i++) {
                char ch = i < s.length() ? s.charAt(i) : FAINT_ON;
                if (ch == FAINT_ON || ch == FAINT_OFF) {
                    if (seg.length() > 0) {
                        String t = seg.toString();
                        p.setAlpha(faint ? Math.round(alpha * FAINT_ALPHA) : alpha);
                        c.drawText(t, left, y, p);
                        left += p.measureText(t);
                        seg.setLength(0);
                    }
                    faint = ch == FAINT_ON;
                } else {
                    seg.append(ch);
                }
            }
        } finally {
            p.setAlpha(alpha);
            p.setTextAlign(align);
        }
    }

    // 鍵上小字：26 鍵 j q x 上的 zh ch sh、r 上的 ng，該腔調裏這個字母自己就是拼寫、或沒有那個聲母時不畫：
    //   詩四 s≠0（沒有翹舌）、香寫 p=2（寫香不分，x j q 拼 xia ji qi）→ 不畫 zh ch sh；一姨影 r=1（rid ri rang）→ 不畫 ng。
    // 設定由 Lua 存在使用者目錄 meihui_accent.txt（一行一個 鍵=值，如 s=0），檔案改過才重讀。
    private static long accentStamp = -1, accentRead;
    private static final int[] accentOpts = new int[128];

    public static void drawSymbol(Canvas c, String s, float x, float y, Paint p) {
        if (hideHint(s)) return;
        c.drawText(s, x, y, p);
    }

    static boolean hideHint(String s) {
        if ("zh".equals(s) || "ch".equals(s) || "sh".equals(s)) return accent('s') != 0 || accent('p') == 2;
        if ("ng".equals(s)) return accent('r') == 1;
        return false;
    }

    /** 腔調設定鍵的值（沒寫的 0）。 */
    static int accent(char key) {
        try {
            File dir = userDir();
            if (dir != null) {
                File f = new File(dir, "meihui_accent.txt");
                long stamp = f.exists() ? f.lastModified() + f.length() : 0;
                long now = android.os.SystemClock.uptimeMillis();
                // 有的檔案系統修改時間只到秒：一秒內連改兩題時間戳不變，所以隔一秒也重讀一次
                if (stamp != accentStamp || now - accentRead > 1000) {
                    accentRead = now;
                    accentStamp = stamp;
                    java.util.Arrays.fill(accentOpts, 0);
                    if (stamp != 0) {
                        BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8));
                        try {
                            for (String line; (line = r.readLine()) != null; ) {
                                line = line.trim();
                                if (line.length() >= 3 && line.charAt(1) == '=' && line.charAt(0) < 128) {
                                    try {
                                        accentOpts[line.charAt(0)] = Integer.parseInt(line.substring(2).trim());
                                    } catch (NumberFormatException ignored) {
                                    }
                                }
                            }
                        } finally {
                            r.close();
                        }
                    }
                }
            }
        } catch (Throwable ignored) {
        }
        return key < 128 ? accentOpts[key] : 0;
    }

    // ───────── 2. emoji 分頁 ─────────
    private static final String HIDE = "\u2060";
    private static final String TONE_FILE = "meihui_emoji_tone.txt";
    private static String lastToneLabel;   // 最後選的膚色分頁名（null＝沒選過）
    private static boolean toneLoaded;

    private static String label(Object tag) {
        try {
            Field f = tag.getClass().getField("label");
            Object v = f.get(tag);
            return v == null ? "" : (String) v;
        } catch (Throwable e) {
            return "";
        }
    }

    private static String strip(String s) {
        while (s.startsWith(HIDE)) s = s.substring(HIDE.length());
        return s;
    }

    /** 頁籤欄顯示的分頁：去掉隱藏分頁。 */
    @SuppressWarnings({"rawtypes", "unchecked"})
    public static List visibleTabs(List tags) {
        ArrayList out = new ArrayList();
        for (Object t : tags) if (!label(t).startsWith(HIDE)) out.add(t);
        return out;
    }

    /** 要切到第 i 頁時：點的是隱藏頁就記下；點的是有膚色版的普通頁、又選過膚色，就換成那一頁。 */
    @SuppressWarnings("rawtypes")
    public static int redirectTab(List tags, int i) {
        try {
            if (i < 0 || i >= tags.size()) return i;
            String l = label(tags.get(i));
            if (l.startsWith(HIDE)) {
                if (!l.equals(lastToneLabel)) {
                    lastToneLabel = l;
                    saveTone();
                }
                return i;
            }
            loadTone();
            if (lastToneLabel != null && strip(lastToneLabel).equals(l)) {
                for (int j = 0; j < tags.size(); j++) if (label(tags.get(j)).equals(lastToneLabel)) return j;
            }
        } catch (Throwable ignored) {
        }
        return i;
    }

    /** 頁籤欄上要亮哪一格：隱藏頁亮它對應的普通頁。 */
    @SuppressWarnings("rawtypes")
    public static int displayTab(List tags, int i) {
        try {
            if (i < 0 || i >= tags.size()) return i;
            String l = label(tags.get(i));
            if (!l.startsWith(HIDE)) return i;
            String base = strip(l);
            for (int j = 0; j < tags.size(); j++) if (label(tags.get(j)).equals(base)) return j;
        } catch (Throwable ignored) {
        }
        return 0;
    }

    // 系統字體畫不出的 emoji（新版 emoji、舊手機）不列，免得一格方框；結果按字串記住
    private static final HashMap<String, Boolean> glyphOk = new HashMap<>();
    private static Paint glyphPaint;

    private static boolean emojiLike(String s) {
        boolean pict = false;
        for (int i = 0; i < s.length(); ) {
            int c = s.codePointAt(i);
            i += Character.charCount(c);
            if (c >= 0x1F000 || (c >= 0x2000 && c <= 0x2BFF) || c == 0x3030 || c == 0x303D || c == 0x3297 || c == 0x3299) pict = true;
            else if (!(c == 0x200D || c == 0xFE0F || c == 0x20E3 || c == '#' || c == '*' || (c >= '0' && c <= '9') || c == 0xA9 || c == 0xAE)) return false;
        }
        return pict;
    }

    /** LiquidWindow 交給 emoji 格子前調這裏：去掉畫不出的 emoji（顏文字等普通文字不動）。 */
    @SuppressWarnings({"rawtypes", "unchecked"})
    public static List dropMissingGlyphs(List items) {
        if (items == null || android.os.Build.VERSION.SDK_INT < 23) return items;
        try {
            if (glyphPaint == null) glyphPaint = new Paint();
            ArrayList out = new ArrayList(items.size());
            for (Object o : items) {
                String t = null;
                try {
                    Object v = getField(o, "text");
                    if (v instanceof String) t = (String) v;
                } catch (Exception ignored) {
                }
                if (t != null && emojiLike(t)) {
                    Boolean ok = glyphOk.get(t);
                    if (ok == null) {
                        ok = glyphPaint.hasGlyph(t);
                        glyphOk.put(t, ok);
                    }
                    if (!ok) continue;
                }
                out.add(o);
            }
            return out;
        } catch (Throwable e) {
            return items;
        }
    }

    private static File userDir() {
        try {
            Field f = Class.forName("com.osfans.trime.core.data.DataManager").getDeclaredField("userDataDir");
            f.setAccessible(true);
            return (File) f.get(null);
        } catch (Throwable e) {
            return null;
        }
    }

    private static void loadTone() {
        if (toneLoaded) return;
        toneLoaded = true;
        try {
            File f = new File(userDir(), TONE_FILE);
            if (!f.exists()) return;
            BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(f), StandardCharsets.UTF_8));
            String s = r.readLine();
            r.close();
            if (s != null && s.startsWith(HIDE)) lastToneLabel = s;
        } catch (Throwable ignored) {
        }
    }

    private static void saveTone() {
        toneLoaded = true;
        try {
            FileOutputStream o = new FileOutputStream(new File(userDir(), TONE_FILE));
            o.write((lastToneLabel + "\n").getBytes(StandardCharsets.UTF_8));
            o.close();
        } catch (Throwable ignored) {
        }
    }

    // ───────── 3. 滑行輸入 ─────────
    private static boolean inner;      // 自己發給子鍵的 CANCEL，不再攔
    private static boolean tracking, gliding;
    private static View view;
    private static int mode;   // 1＝客／普／混打 26 鍵；2＝薪典極速客鍵。都由 Lua 挑音節
    private static final ArrayList<Rect> keyRects = new ArrayList<>();
    private static final ArrayList<String> keyChars = new ArrayList<>();
    private static final ArrayList<View> keyViews = new ArrayList<>();
    private static View pressedKey;   // 滑行時手指下那個鍵：顯示按下效果（2026-12-20 用戶：原本只有第一個鍵亮）
    private static float keyW;
    private static final ArrayList<float[]> pts = new ArrayList<>();      // x, y, t
    private static final ArrayList<String> letters = new ArrayList<>();
    private static final ArrayList<int[]> segs = new ArrayList<>();       // 每個字母在 pts 裏的起止
    private static Paint trailPaint;

    private static Object getField(Object o, String name) throws Exception {
        Class<?> c = o.getClass();
        while (c != null) {
            try {
                Field f = c.getDeclaredField(name);
                f.setAccessible(true);
                return f.get(o);
            } catch (NoSuchFieldException e) {
                c = c.getSuperclass();
            }
        }
        throw new NoSuchFieldException(name);
    }

    /** 這塊鍵盤能不能滑行：26 個單字母鍵都在、底排空格是客／普／混打（mode 1），
     *  或有 zh ch sh ng 鍵的薪典極速客鍵（mode 2）。順便記下各字母鍵的位置。 */
    private static boolean prepare(ViewGroup v) {
        keyRects.clear();
        keyChars.clear();
        keyViews.clear();
        mode = 0;
        try {
            boolean[] seen = new boolean[26];
            int n = 0, digraphs = 0;
            float w = 0;
            for (int i = 0; i < v.getChildCount(); i++) {
                View child = v.getChildAt(i);
                Object key;
                try {
                    key = getField(child, "key");
                } catch (Exception e) {
                    continue;
                }
                Object keyDef = getField(key, "keyDef");
                String click = String.valueOf(getField(keyDef, "click"));
                if (click.contains("Space_mix") || click.contains("Space_hakka") || click.contains("Space_putong")) mode = 1;
                Method gl = key.getClass().getMethod("getLabel");
                Object lab = gl.invoke(key);
                String s = lab == null ? "" : lab.toString();
                if (s.equals("zh") || s.equals("ch") || s.equals("sh") || s.equals("ng")) {
                    Rect r = new Rect();
                    child.getHitRect(r);
                    keyRects.add(r);
                    keyChars.add(s);
                    keyViews.add(child);
                    digraphs++;
                } else if (s.length() == 1 && s.charAt(0) >= 'a' && s.charAt(0) <= 'z') {
                    Rect r = new Rect();
                    child.getHitRect(r);
                    keyRects.add(r);
                    keyChars.add(s);
                    keyViews.add(child);
                    if (!seen[s.charAt(0) - 'a']) {
                        seen[s.charAt(0) - 'a'] = true;
                        n++;
                    }
                    w = Math.max(w, r.width());
                }
            }
            keyW = w;
            if (n == 26 && mode != 0) return true;
            if (digraphs == 4 && n >= 20) {
                mode = 2;
                return true;
            }
            mode = 0;
            return false;
        } catch (Throwable e) {
            return false;
        }
    }

    /** core：只認鍵心（四邊各縮 20%），極速客鍵中途經過的鍵用。 */
    private static String keyAt(float x, float y, boolean core) {
        for (int i = 0; i < keyRects.size(); i++) {
            Rect r = keyRects.get(i);
            if (!r.contains((int) x, (int) y)) continue;
            if (core) {
                float ix = r.width() * 0.2f, iy = r.height() * 0.2f;
                if (x < r.left + ix || x > r.right - ix || y < r.top + iy || y > r.bottom - iy) return null;
            }
            return keyChars.get(i);
        }
        return null;
    }

    private static void addPoint(float x, float y, long t) {
        addPoint(x, y, t, false);
    }

    private static void addPoint(float x, float y, long t, boolean core) {
        pts.add(new float[]{x, y, t});
        String k = keyAt(x, y, core);
        int idx = pts.size() - 1;
        if (k == null) return;
        if (letters.isEmpty() || !letters.get(letters.size() - 1).equals(k)) {
            letters.add(k);
            segs.add(new int[]{idx, idx});
        } else {
            segs.get(segs.size() - 1)[1] = idx;
        }
    }

    /** 手指下的鍵亮起、離開的鍵還原；x、y 為 NaN 時全部還原。 */
    private static void pressAt(float x, float y) {
        View hit = null;
        if (!Float.isNaN(x)) {
            for (int i = 0; i < keyRects.size(); i++) {
                if (keyRects.get(i).contains((int) x, (int) y)) {
                    hit = keyViews.get(i);
                    break;
                }
            }
        }
        if (hit == pressedKey) return;
        if (pressedKey != null) setKeyPressed(pressedKey, false);
        pressedKey = hit;
        if (hit != null) setKeyPressed(hit, true);
    }

    /** KeyView 按 key.isPressed 畫按下外觀（不看 View.isPressed）；直接設欄位，不走 setPressedState（放開時會切換 sticky 鍵）。 */
    private static void setKeyPressed(View kv, boolean on) {
        try {
            Object key = getField(kv, "key");
            Field f = key.getClass().getField("isPressed");
            f.setBoolean(key, on);
        } catch (Throwable ignored) {
        }
        kv.invalidate();
    }

    private static void reset() {
        pressAt(Float.NaN, Float.NaN);
        tracking = false;
        gliding = false;
        pts.clear();
        letters.clear();
        segs.clear();
    }

    private static void cancelChildren(ViewGroup v, MotionEvent ev) {
        MotionEvent c = MotionEvent.obtain(ev);
        c.setAction(MotionEvent.ACTION_CANCEL);
        inner = true;
        try {
            v.dispatchTouchEvent(c);
        } finally {
            inner = false;
            c.recycle();
        }
    }

    /** KeyboardView.dispatchTouchEvent 先調這裏；回 true＝滑行吃掉了，不再給鍵。 */
    public static boolean onTouch(ViewGroup v, MotionEvent ev) {
        if (inner) return false;
        try {
            int a = ev.getActionMasked();
            if (a == MotionEvent.ACTION_DOWN) {
                reset();
                if (ev.getPointerCount() != 1 || !prepare(v)) return false;
                view = v;
                addPoint(ev.getX(), ev.getY(), ev.getEventTime());
                tracking = !letters.isEmpty();
                return false;
            }
            if (!tracking || v != view) return false;
            if (a == MotionEvent.ACTION_POINTER_DOWN) {   // 第二根手指：不算滑行
                boolean g = gliding;
                reset();
                v.invalidate();
                return g;
            }
            if (a == MotionEvent.ACTION_MOVE) {
                boolean core = mode == 2;
                for (int h = 0; h < ev.getHistorySize(); h++) addPoint(ev.getHistoricalX(h), ev.getHistoricalY(h), ev.getHistoricalEventTime(h), core);
                addPoint(ev.getX(), ev.getY(), ev.getEventTime(), core);
                if (!gliding && letters.size() >= 3) {
                    gliding = true;
                    cancelChildren(v, ev);
                }
                if (gliding) {
                    pressAt(ev.getX(), ev.getY());
                    v.invalidate();
                }
                return gliding;
            }
            if (a == MotionEvent.ACTION_UP) {
                addPoint(ev.getX(), ev.getY(), ev.getEventTime());
                if (!gliding && letters.size() == 2) {
                    // 只滑到隔壁鍵：任何方向滑夠遠都算音節（i 上滑到 n＝in）。2026-12-20 用戶：往上也是打字優先，
                    // 鍵上小字的符號長按才出；在本鍵裏短短上滑沒到隔壁鍵，仍照 Trime 出符號
                    float[] p0 = pts.get(0), p1 = pts.get(pts.size() - 1);
                    float dx = Math.abs(p1[0] - p0[0]), dy = Math.abs(p1[1] - p0[1]);
                    if (Math.max(dx, dy) > keyW * 0.6f) {
                        gliding = true;
                        cancelChildren(v, ev);
                    }
                }
                if (gliding) {
                    String syl = mode == 2 ? encodeK() : encode();
                    reset();
                    v.invalidate();
                    send(v, syl);
                    return true;
                }
                reset();
                return false;
            }
            if (a == MotionEvent.ACTION_CANCEL) {
                boolean g = gliding;
                reset();
                if (g) v.invalidate();
                return g;
            }
        } catch (Throwable e) {
            reset();
        }
        return false;
    }

    /** 每個經過的字母是不是“有意的”：首尾、拐彎處、停留久的算。 */
    private static boolean[] strongLetters() {
        int n = letters.size();
        boolean[] strong = new boolean[n];
        strong[0] = true;
        strong[n - 1] = true;
        float reach = Math.max(keyW * 0.45f, 8f);
        for (int k = 1; k < n - 1; k++) {
            int[] sg = segs.get(k);
            if (pts.get(sg[1])[2] - pts.get(sg[0])[2] > 160) {
                strong[k] = true;
                continue;
            }
            for (int i = sg[0]; i <= sg[1] && !strong[k]; i++) {
                float[] p = pts.get(i);
                float[] b = along(i, -1, reach), f = along(i, 1, reach);
                if (b == null || f == null) continue;
                double a1 = Math.atan2(p[1] - b[1], p[0] - b[0]), a2 = Math.atan2(f[1] - p[1], f[0] - p[0]);
                double d = Math.abs(a2 - a1);
                if (d > Math.PI) d = 2 * Math.PI - d;
                if (d > Math.toRadians(30)) strong[k] = true;
            }
        }
        return strong;
    }

    private static float[] along(int i, int dir, float reach) {
        float[] p = pts.get(i);
        for (int j = i + dir; j >= 0 && j < pts.size(); j += dir) {
            float[] q = pts.get(j);
            if (Math.hypot(q[0] - p[0], q[1] - p[1]) >= reach) return q;
        }
        return null;
    }

    /** 經過的字母，有意的連寫兩次（經過的字母不會連續重複，不會混）。挑音節交給 Lua（按用戶腔調）。 */
    static String encode() {
        boolean[] strong = strongLetters();
        StringBuilder sb = new StringBuilder();
        for (int k = 0; k < letters.size(); k++) {
            sb.append(letters.get(k));
            if (strong[k]) sb.append(letters.get(k));
        }
        return sb.toString();
    }

    // ── 極速客鍵：哪些鍵是有意的 ──
    private static boolean isVowel(String k) {
        return k.length() == 1 && "aeiou".indexOf(k.charAt(0)) >= 0;
    }

    private static Rect rectOf(String k) {
        int i = keyChars.indexOf(k);
        return i < 0 ? null : keyRects.get(i);
    }

    /**
     * 首尾固定；元音裏有意的：
     *  · 從上下排進元音排的第一個元音（fmngin 的 i、fuain 的 u；zh z k 在元音排裏，橫着進 o 不算有意，只是路過）；
     *  · 左右折返處（ngiaueuai 的 e）：前一個元音到它、它到下一個元音（後面沒元音就看末鍵）方向相反；
     *  · 停留久的（要冷僻的拼法就在那個鍵上停一下）；
     *  · 末鍵是韻尾、最後一個元音不在韻尾正下（上）方：斜着出去的，算有意（guan 的 a）。
     *    在正下方又是順着同一方向滑到的（fuain 的 i：u→a→i 一路往左，n 就在 i 上面）只是路過。
     * 路過的元音 Lua 能拼就用上（guain＝guan、直線 diau＝diau、koi＝koi；fuan 拼不成，fuain＝fun）；
     * 直滑 kia、sia、koi 照出；要跳過就從上排或下排繞開（diu、gun、ki）。路過的聲母都刪。
     */
    static boolean[] strongK() {
        int n = letters.size();
        boolean[] st = new boolean[n];
        st[0] = st[n - 1] = true;
        float eps = keyW * 0.1f;
        String last = letters.get(n - 1);
        Rect lastR = rectOf(last);
        boolean entered = isVowel(letters.get(0));
        int lastV = -1;
        for (int k = 0; k < n; k++) if (isVowel(letters.get(k))) lastV = k;
        for (int k = 1; k < n - 1; k++) {
            String c = letters.get(k);
            int[] sg = segs.get(k);
            if (pts.get(sg[1])[2] - pts.get(sg[0])[2] > 160) st[k] = true;
            if (!isVowel(c)) continue;
            Rect r = rectOf(c), pr = rectOf(letters.get(k - 1));
            if (r == null || pr == null) continue;
            boolean prevV = isVowel(letters.get(k - 1));
            if (!entered) {
                entered = true;
                if (!prevV && Math.abs(pr.centerY() - r.centerY()) > r.height() / 2) st[k] = true;
            }
            Rect nr = isVowel(letters.get(k + 1)) ? rectOf(letters.get(k + 1)) : lastR;
            if (prevV && nr != null) {
                float in = r.centerX() - pr.centerX(), out = nr.centerX() - r.centerX();
                if (Math.abs(in) > eps && Math.abs(out) > eps && in * out < 0) st[k] = true;
            }
            if (k == lastV && !isVowel(last) && lastR != null
                    && (lastR.centerX() < r.left || lastR.centerX() > r.right)) st[k] = true;
        }
        return st;
    }

    /** zh ch sh ng 送成 j q x r（一鍵一字母，n→ng 才不會和“連送兩次”混），有意的連送兩次。
     *  zh z k 和元音同一排，橫着過的 o 照樣能拼就算（直滑 koi＝koi；要 ki 就從上排或下排跳過 o，2026-12-20 用戶）。 */
    static String encodeK() {
        boolean[] st = strongK();
        StringBuilder sb = new StringBuilder();
        for (int k = 0; k < letters.size(); k++) {
            String c = letters.get(k);
            String o = c.equals("zh") ? "j" : c.equals("ch") ? "q" : c.equals("sh") ? "x" : c.equals("ng") ? "r" : c;
            sb.append(o);
            if (st[k]) sb.append(o);
        }
        return sb.toString();
    }

    private static void send(View v, String syl) {
        if (syl == null || syl.isEmpty()) return;
        try {
            Object l = getField(v, "keyboardActionListener");
            Method onKey = null;
            for (Method m : l.getClass().getDeclaredMethods()) {
                if (m.getName().equals("onKey") && m.getParameterTypes().length == 2
                        && m.getParameterTypes()[0] == int.class && m.getParameterTypes()[1] == int.class) onKey = m;
            }
            if (onKey == null) return;
            onKey.setAccessible(true);
            // Control+Alt+z 字母… Control+Alt+z：Lua（meihui_accent_processor）收齊了挑音節
            int chord = KeyEvent.META_CTRL_ON | KeyEvent.META_CTRL_LEFT_ON | KeyEvent.META_ALT_ON | KeyEvent.META_ALT_LEFT_ON;
            onKey.invoke(l, KeyEvent.KEYCODE_Z, chord);
            for (int i = 0; i < syl.length(); i++) {
                char c = syl.charAt(i);
                if (c >= 'a' && c <= 'z') onKey.invoke(l, KeyEvent.KEYCODE_A + (c - 'a'), 0);
            }
            onKey.invoke(l, KeyEvent.KEYCODE_Z, chord);
        } catch (Throwable ignored) {
        }
    }

    /** KeyboardView.dispatchDraw 畫完鍵後調這裏：滑行時畫手指軌跡；順便查更新、給 ⚙ 掛紅點。 */
    public static void drawTrail(ViewGroup v, Canvas c) {
        try {
            updateTick(v);
        } catch (Throwable ignored) {
        }
        if (!gliding || v != view || pts.size() < 2) return;
        if (trailPaint == null) {
            trailPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
            trailPaint.setStyle(Paint.Style.STROKE);
            trailPaint.setStrokeCap(Paint.Cap.ROUND);
            trailPaint.setStrokeJoin(Paint.Join.ROUND);
            trailPaint.setColor(0xCCE0907F);
        }
        trailPaint.setStrokeWidth(4f * v.getResources().getDisplayMetrics().density);
        Path p = new Path();
        float[] q = pts.get(0);
        p.moveTo(q[0], q[1]);
        for (int i = 1; i < pts.size(); i++) p.lineTo(pts.get(i)[0], pts.get(i)[1]);
        c.drawPath(p, trailPaint);
    }

    // ───────── 4. 頂欄半邊圓角 ─────────
    /**
     * ToolButton.backgroundStateDrawable 設完圓角後調這裏，r 是 corner_radius×density（px）。
     * corner_radius −1…−999：只圓左邊兩角（半徑取絕對值）；≤ −1000：只圓右邊（半徑 −r−1000）；非負照舊。
     */
    public static void toolCorners(android.graphics.drawable.GradientDrawable d, float r) {
        if (r >= 0 || d == null) return;
        float dp = android.content.res.Resources.getSystem().getDisplayMetrics().density;
        float raw = -r / dp;
        boolean right = raw >= 999.5f;
        float px = (right ? raw - 1000f : raw) * dp;
        d.setCornerRadii(right ? new float[]{0, 0, px, px, px, px, 0, 0} : new float[]{px, px, 0, 0, 0, 0, px, px});
    }

    // ───────── 5. 更新紅點 ─────────
    private static final String CHECK_FILE = "meihui_update_check.txt";   // 使用者目錄：查的時間、網站 App 打包時間、網站詞表版本
    private static final long CHECK_EVERY = 6L * 3600 * 1000, RETRY = 30L * 60 * 1000;
    private static final java.util.concurrent.atomic.AtomicBoolean CHECKING = new java.util.concurrent.atomic.AtomicBoolean();
    private static volatile String remoteApp, remoteDict;
    private static volatile long checkedAt = -1;
    private static String localApp, localDict;
    private static long localDictRead, tickAt;
    private static android.content.Context appCtx;
    private static View gearView;
    private static android.graphics.drawable.ShapeDrawable gearDot;
    private static boolean gearDotOn;

    private static void updateTick(View v) {
        long now = android.os.SystemClock.uptimeMillis();
        if (now - tickAt < 1000) return;
        tickAt = now;
        if (appCtx == null) appCtx = v.getContext().getApplicationContext();
        maybeCheck();
        badgeGear(v);
        try {
            Weather.tick(v);   // 頂欄“拼”換成天氣、溫度、溼度輪流（設置頁“天氣”）
        } catch (Throwable ignored) {
        }
    }

    private static void loadCheck() {
        if (checkedAt >= 0) return;
        checkedAt = 0;
        File dir = userDir();
        if (dir == null) return;
        try {
            BufferedReader r = new BufferedReader(new InputStreamReader(new FileInputStream(new File(dir, CHECK_FILE)), StandardCharsets.UTF_8));
            try {
                String[] t = r.readLine().split("\t", -1);
                checkedAt = Long.parseLong(t[0]);
                remoteApp = t.length > 1 && !t[1].isEmpty() ? t[1] : null;
                remoteDict = t.length > 2 && !t[2].isEmpty() ? t[2] : null;
            } finally {
                r.close();
            }
        } catch (Throwable ignored) {
        }
    }

    private static void maybeCheck() {
        loadCheck();
        final long now = System.currentTimeMillis();
        if (Math.abs(now - checkedAt) < CHECK_EVERY || !CHECKING.compareAndSet(false, true)) return;
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    String a = null, d = null;
                    try {
                        a = new org.json.JSONObject(new String(DictUpdate.get(AppUpdate.BASE + "app.json?t=" + now),
                                StandardCharsets.UTF_8)).getString("build");
                    } catch (Throwable ignored) {
                    }
                    try {
                        d = new org.json.JSONObject(new String(DictUpdate.get(DictUpdate.BASE + "manifest.json?t=" + now),
                                StandardCharsets.UTF_8)).getString("version");
                    } catch (Throwable ignored) {
                    }
                    if (a == null && d == null) {   // 沒網：半小時後再試
                        checkedAt = now - CHECK_EVERY + RETRY;
                        return;
                    }
                    if (a != null) remoteApp = a;
                    if (d != null) remoteDict = d;
                    checkedAt = now;
                    File dir = userDir();
                    if (dir != null) {
                        FileOutputStream os = new FileOutputStream(new File(dir, CHECK_FILE));
                        try {
                            os.write((now + "\t" + (remoteApp == null ? "" : remoteApp) + "\t"
                                    + (remoteDict == null ? "" : remoteDict) + "\n").getBytes(StandardCharsets.UTF_8));
                        } finally {
                            os.close();
                        }
                    }
                } catch (Throwable ignored) {
                } finally {
                    CHECKING.set(false);
                }
            }
        }, "meihui-update-badge").start();
    }

    static boolean appNew() {
        loadCheck();
        String r = remoteApp;
        if (r == null) return false;
        if (localApp == null && appCtx != null) {
            String v = AppUpdate.localVersion(appCtx);
            localApp = v == null ? "" : AppUpdate.build(v);   // 沒有版本檔的舊包：當作比網站舊
        }
        return localApp != null && r.compareTo(localApp) > 0;
    }

    static boolean dictNew() {
        loadCheck();
        String r = remoteDict;
        if (r == null) return false;
        long now = android.os.SystemClock.uptimeMillis();
        if (appCtx != null && (localDict == null || now - localDictRead > 2000)) {   // 更新詞表後版本檔會換，隔兩秒重讀
            localDictRead = now;
            String v = DictUpdate.readVersion(DictUpdate.sharedDir(appCtx));
            localDict = v == null ? "" : v;
        }
        return localDict != null && r.compareTo(localDict) > 0;
    }

    /** 頂欄最左的 ToolButton（⚙）右上角掛紅點（ViewOverlay，不動引擎畫法）。 */
    private static void badgeGear(View kv) {
        boolean on = appNew() || dictNew();
        View g = findGear(kv.getRootView());
        if (g == null) return;
        if (g != gearView) {
            if (gearView != null && gearDot != null && gearDotOn) gearView.getOverlay().remove(gearDot);
            gearView = g;
            gearDotOn = false;
        }
        if (gearDot == null) {
            gearDot = new android.graphics.drawable.ShapeDrawable(new android.graphics.drawable.shapes.OvalShape());
            gearDot.getPaint().setColor(0xFFC44536);
        }
        if (on) {
            float dp = g.getResources().getDisplayMetrics().density;
            int r = Math.round(3.5f * dp), cx = g.getWidth() / 2 + Math.round(10 * dp), cy = g.getHeight() / 2 - Math.round(10 * dp);
            gearDot.setBounds(cx - r, cy - r, cx + r, cy + r);
            if (!gearDotOn) g.getOverlay().add(gearDot);
            g.invalidate();
        } else if (gearDotOn) {
            g.getOverlay().remove(gearDot);
            g.invalidate();
        }
        gearDotOn = on;
    }

    private static View findGear(View root) {
        ArrayList<View> found = new ArrayList<>();
        collectTools(root, found);
        View best = null;
        int bx = Integer.MAX_VALUE;
        int[] loc = new int[2];
        for (View t : found) {
            if (!t.isShown() || t.getWidth() == 0) continue;
            t.getLocationOnScreen(loc);
            if (loc[0] < bx) {
                bx = loc[0];
                best = t;
            }
        }
        return best;
    }

    private static void collectTools(View v, ArrayList<View> out) {
        if (v.getClass().getName().endsWith(".ToolButton")) out.add(v);
        if (v instanceof ViewGroup) {
            ViewGroup g = (ViewGroup) v;
            for (int i = 0; i < g.getChildCount(); i++) collectTools(g.getChildAt(i), out);
        }
    }

    // ── 黑屏保險（patch_engine.sh 掛在 TrimeInputMethodService.onStartInputView 開頭）──
    // 覆蓋安裝後第一次彈鍵盤，主題（ColorManager.scope）還沒好，onCreateInputView 就不建鍵盤、之後也不補，
    // 鍵盤窗口空着蓋住應用。這裏見沒有鍵盤就補建；主題還沒好就每 200ms 再看，最多 20 秒。
    private static final int ENSURE_TRIES = 100;

    public static void ensureInputView(android.inputmethodservice.InputMethodService svc) {
        ensureInputView(svc, 0);
    }

    private static void ensureInputView(final android.inputmethodservice.InputMethodService svc, final int tries) {
        boolean retry = false;
        try {
            Field fv = svc.getClass().getField("inputView");
            if (fv.get(svc) != null) return;
            Object scope = Class.forName("com.osfans.trime.data.theme.ColorManager").getField("scope").get(null);
            if (scope == null) {
                retry = true;
            } else {
                Method rep = null;
                for (Method m : svc.getClass().getMethods()) {
                    if (m.getName().equals("replaceInputViews") && m.getParameterTypes().length == 1) rep = m;
                }
                if (rep == null) return;
                rep.invoke(svc, scope);
                Object iv = fv.get(svc);
                android.view.inputmethod.EditorInfo ei = svc.getCurrentInputEditorInfo();
                if (iv == null) {
                    retry = true;
                } else if (tries > 0 && ei != null) {   // 同步補建時 onStartInputView 接着會 startInput；延後補建的自己來
                    iv.getClass().getMethod("startInput", android.view.inputmethod.EditorInfo.class, boolean.class).invoke(iv, ei, false);
                }
            }
        } catch (Throwable t) {
            retry = true;   // rime 還沒初始化等：稍後再試
        }
        if (retry && tries < ENSURE_TRIES) {
            new android.os.Handler(android.os.Looper.getMainLooper()).postDelayed(new Runnable() {
                @Override public void run() {
                    ensureInputView(svc, tries + 1);
                }
            }, 200);
        }
    }
}
