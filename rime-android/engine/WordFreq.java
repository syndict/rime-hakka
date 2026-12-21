package com.syndict.kewen;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.inputmethodservice.InputMethodService;
import android.os.Bundle;
import android.text.InputType;
import android.view.inputmethod.EditorInfo;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.LinearLayout;
import android.widget.TextView;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;

/**
 * 詞頻採集（設置頁“詞頻採集”卡打開的對話框，默認關閉）。
 *
 * 勾選後，從候選上屏的詞（Rime 提交的字串，patch_engine.sh 在 CommitProto→commitText 那一下插 onCommit）
 * 只要全是漢字、1–8 個字就記下；每滿 {@link #BATCH} 個，打亂順序 POST 到網站 {@link #URL_UPLOAD}，
 * 幫網站估詞頻。不收：密碼框、App 標了“不要學習輸入”（IME_FLAG_NO_PERSONALIZED_LEARNING）的框、
 * 英文字母、數字、標點、剪貼板和符號頁上屏的東西。只傳詞本身，不帶設備號、時間。
 * 沒傳出去的存在 App 私有目錄 kewen_wordfreq.txt（最多留 {@link #MAX_KEEP} 個）；關掉時連同未傳的一起清掉。
 */
public final class WordFreq extends Activity {
    static final String URL_UPLOAD = "https://www.syndict.com/api/ime/word-freq";
    static final int BATCH = 100;
    static final int MAX_KEEP = 300;
    static final int MAX_LEN = 8;
    static final long RETRY_MS = 10 * 60_000L;
    static final String PREFS = "kewen";
    static final String KEY = "word_freq";
    static final String FILE = "kewen_wordfreq.txt";

    private static final Object LOCK = new Object();
    private static Boolean enabled;                      // null＝還沒讀設定
    private static ArrayList<String> buf;                // null＝還沒讀檔
    private static boolean sending;
    private static long lastFail;

    // ───────── 收詞（輸入法進程） ─────────

    /** Rime 上屏時調（TrimeInputMethodService.commitText 之前）。任何異常都吞掉，不影響打字。 */
    public static void onCommit(InputMethodService ime, String text) {
        try {
            if (ime == null || text == null || !isOn(ime) || !isHanWord(text) || privateField(ime.getCurrentInputEditorInfo())) return;
            final Context app = ime.getApplicationContext();
            final ArrayList<String> batch;
            synchronized (LOCK) {
                load(app);
                buf.add(text);
                while (buf.size() > MAX_KEEP) buf.remove(0);
                save(app);
                if (sending || buf.size() < BATCH || System.currentTimeMillis() - lastFail < RETRY_MS) return;
                sending = true;
                batch = new ArrayList<>(buf.subList(0, BATCH));
            }
            new Thread(new Runnable() {
                @Override public void run() { upload(app, batch); }
            }, "kewen-wordfreq").start();
        } catch (Throwable ignored) {
        }
    }

    static boolean isHanWord(String s) {
        int n = 0;
        for (int i = 0; i < s.length(); ) {
            int c = s.codePointAt(i);
            if (Character.UnicodeScript.of(c) != Character.UnicodeScript.HAN || !Character.isLetter(c)) return false;
            i += Character.charCount(c);
            if (++n > MAX_LEN) return false;
        }
        return n > 0;
    }

    /** 密碼框、要求不學習輸入的框不收。 */
    static boolean privateField(EditorInfo ei) {
        if (ei == null) return true;
        if ((ei.imeOptions & 0x1000000) != 0) return true;   // EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING（API 26）
        int cls = ei.inputType & InputType.TYPE_MASK_CLASS;
        int v = ei.inputType & InputType.TYPE_MASK_VARIATION;
        if (cls == InputType.TYPE_CLASS_NUMBER) return v == InputType.TYPE_NUMBER_VARIATION_PASSWORD;
        return cls == InputType.TYPE_CLASS_TEXT && (v == InputType.TYPE_TEXT_VARIATION_PASSWORD
                || v == InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD || v == InputType.TYPE_TEXT_VARIATION_WEB_PASSWORD);
    }

    private static void upload(Context app, List<String> batch) {
        boolean ok = false;
        try {
            ArrayList<String> shuffled = new ArrayList<>(batch);
            Collections.shuffle(shuffled);
            JSONObject body = new JSONObject();
            body.put("v", 1);
            body.put("words", new JSONArray(shuffled));
            byte[] data = body.toString().getBytes(StandardCharsets.UTF_8);
            HttpURLConnection c = (HttpURLConnection) new URL(URL_UPLOAD).openConnection();
            c.setConnectTimeout(15000);
            c.setReadTimeout(15000);
            c.setRequestMethod("POST");
            c.setDoOutput(true);
            c.setRequestProperty("Content-Type", "application/json; charset=utf-8");
            c.setRequestProperty("User-Agent", "KewenIME");
            c.setFixedLengthStreamingMode(data.length);
            OutputStream o = c.getOutputStream();
            o.write(data);
            o.close();
            ok = c.getResponseCode() / 100 == 2;
            c.disconnect();
        } catch (Throwable ignored) {
        }
        synchronized (LOCK) {
            sending = false;
            if (!ok) {
                lastFail = System.currentTimeMillis();
                return;
            }
            lastFail = 0;
            // 傳的是開頭那 BATCH 個；這期間被關掉（buf 已清）就不用動
            if (buf != null && buf.size() >= batch.size() && buf.subList(0, batch.size()).equals(batch)) {
                buf.subList(0, batch.size()).clear();
                save(app);
            }
        }
    }

    // ───────── 設定、暫存檔 ─────────

    static boolean isOn(Context ctx) {
        Boolean e = enabled;
        if (e == null) {
            e = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean(KEY, false);
            enabled = e;
        }
        return e;
    }

    static void setOn(Context ctx, boolean on) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean(KEY, on).apply();
        synchronized (LOCK) {
            enabled = on;
            if (!on) {
                buf = new ArrayList<>();
                new File(ctx.getFilesDir(), FILE).delete();
            }
        }
    }

    static int pending(Context ctx) {
        synchronized (LOCK) {
            load(ctx.getApplicationContext());
            return buf.size();
        }
    }

    private static void load(Context ctx) {
        if (buf != null) return;
        buf = new ArrayList<>();
        try {
            File f = new File(ctx.getFilesDir(), FILE);
            if (!f.exists()) return;
            FileInputStream in = new FileInputStream(f);
            byte[] b = new byte[(int) Math.min(f.length(), 64 << 10)];
            int n = 0, r;
            while (n < b.length && (r = in.read(b, n, b.length - n)) > 0) n += r;
            in.close();
            for (String s : new String(b, 0, n, StandardCharsets.UTF_8).split("\n")) if (!s.isEmpty() && isHanWord(s)) buf.add(s);
        } catch (Throwable ignored) {
        }
    }

    private static void save(Context ctx) {
        try {
            StringBuilder sb = new StringBuilder();
            for (String s : buf) sb.append(s).append('\n');
            FileOutputStream o = new FileOutputStream(new File(ctx.getFilesDir(), FILE));
            o.write(sb.toString().getBytes(StandardCharsets.UTF_8));
            o.close();
        } catch (Throwable ignored) {
        }
    }

    // ───────── 對話框 ─────────

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        float dp = getResources().getDisplayMetrics().density;
        int pad = (int) (22 * dp);
        // 對話框是淺色，子視圖也要用淺色主題建（Activity 本身是透明深色主題，直接用 this 字會是白的）
        Context lt = new android.view.ContextThemeWrapper(this, android.R.style.Theme_DeviceDefault_Light_Dialog_Alert);
        LinearLayout box = new LinearLayout(lt);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setPadding(pad, (int) (8 * dp), pad, 0);
        final CheckBox cb = new CheckBox(lt);
        cb.setText("參與詞頻採集");
        cb.setTextSize(16);
        cb.setTextColor(0xFF0D0D0D);
        cb.setChecked(isOn(this));
        final TextView note = new TextView(lt);
        note.setTextSize(14);
        note.setTextColor(0xFF5D5D5D);
        note.setLineSpacing(0, 1.25f);
        note.setPadding(0, (int) (8 * dp), 0, 0);
        box.addView(cb);
        box.addView(note);
        showNote(note, cb.isChecked());
        cb.setOnCheckedChangeListener(new CompoundButton.OnCheckedChangeListener() {
            @Override public void onCheckedChanged(CompoundButton b, boolean on) {
                setOn(WordFreq.this, on);
                showNote(note, on);
            }
        });
        AlertDialog dlg = new AlertDialog.Builder(this, AlertDialog.THEME_DEVICE_DEFAULT_LIGHT)
                .setTitle("詞頻採集")
                .setView(box)
                .setPositiveButton("完成", null)
                .create();
        dlg.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override public void onDismiss(DialogInterface d) { finish(); }
        });
        dlg.show();
    }

    private void showNote(TextView t, boolean on) {
        String s = "勾選後，你從候選選出的漢字詞每滿 " + BATCH + " 個，打亂順序傳到薪典網站，協助詞頻建設，"
                + "讓常用詞排得更準。\n\n只傳詞本身，不傳設備、帳號、時間和前後文；"
                + "密碼框、英文、數字、標點、剪貼板內容不收。默認關閉，隨時可取消，取消時未傳的一起刪掉。";
        if (on) s += "\n\n已攢 " + pending(this) + "／" + BATCH + " 個。";
        t.setText(s);
    }
}
