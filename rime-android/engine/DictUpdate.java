package com.syndict.kewen;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.widget.Button;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Pattern;
import java.util.zip.GZIPInputStream;

/**
 * 設置頁“詞表”卡：從薪典網站下載新詞表，不用重裝 App。
 *
 * 網站 /shuru/dict/manifest.json（打字法目錄 make_dict_update.py 生成）列出這一版的詞庫檔、SHA-256、gz 壓縮包路徑。
 * 本機版本記在 shared/meihui_dict_version.txt（APK 自帶一份，更新後換成網站的）。
 * 網站版本不比本機新 → “暫無更新”；新 → 只下載 SHA-256 和本機不同的檔，全部校驗通過才一起換上，
 * 再發 com.osfans.trime.action.DEPLOY 讓輸入法重新部署。
 *
 * 檔放在 Trime 的 sharedDataDir（APK 資產複製到的地方）：之後裝新版 APK，Trime 只覆蓋 APK 裏真的變了的檔，
 * 下載的新詞表不會被舊包蓋回去；新包帶的詞表較新時照常換上。
 * 只收 meihui_*.dict.yaml／meihui_*.txt 這類數據檔，不收方案、Lua（那些改了要出新 APK）。
 */
public final class DictUpdate extends Activity {
    static final String BASE = "https://www.syndict.com/shuru/dict/";
    static final String PAGE = "https://www.syndict.com/shuru/";
    /** manifest 的 format 比這個大＝新詞表要新版 App 才認得。 */
    static final int FORMAT = 2;   // 2026-12-21：詞庫加遇攝三等標記 zhyu ngyu
    static final String VERSION_FILE = "meihui_dict_version.txt";
    static final Pattern NAME = Pattern.compile("meihui_[a-z0-9_]+\\.(dict\\.yaml|txt)");
    static final Pattern PATH = Pattern.compile("[a-z0-9_.\\-/]+\\.gz");
    static final long MAX_FILE = 200L << 20;
    static final String DEPLOY = "com.osfans.trime.action.DEPLOY";
    static final AtomicBoolean BUSY = new AtomicBoolean();

    private final Handler ui = new Handler(Looper.getMainLooper());
    private AlertDialog dlg;
    private volatile Plan plan;

    static final class Item {
        String name, sha, path;
        long size, gzSize;
    }

    static final class Plan {
        String version, local, note;
        List<Item> items = new ArrayList<>();
        long bytes;
    }

    @Override
    protected void onCreate(Bundle saved) {
        super.onCreate(saved);
        dlg = new AlertDialog.Builder(this, AlertDialog.THEME_DEVICE_DEFAULT_LIGHT)
                .setTitle("詞表更新")
                .setMessage("正在連接薪典網站…")
                .setNegativeButton("關閉", null)
                .setPositiveButton(" ", null)
                .create();
        dlg.setCanceledOnTouchOutside(false);
        dlg.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override public void onDismiss(DialogInterface d) { finish(); }
        });
        dlg.show();
        dlg.getButton(DialogInterface.BUTTON_POSITIVE).setVisibility(android.view.View.GONE);
        if (BUSY.get()) {
            say("上一次更新還在進行，稍候再點一次看看。", null, null);
            return;
        }
        check();
    }

    @Override
    protected void onDestroy() {
        if (dlg != null && dlg.isShowing()) {
            dlg.setOnDismissListener(null);
            dlg.dismiss();
        }
        super.onDestroy();
    }

    // ── 界面 ──

    /** 換提示文字；positive 為 null 時只留“關閉”。 */
    private void say(final String msg, final String positive, final Runnable action) {
        ui.post(new Runnable() {
            @Override public void run() {
                if (isFinishing() || dlg == null) return;
                dlg.setMessage(msg);
                Button ok = dlg.getButton(DialogInterface.BUTTON_POSITIVE);
                Button no = dlg.getButton(DialogInterface.BUTTON_NEGATIVE);
                no.setText(positive == null ? "關閉" : "以後再說");
                if (positive == null) {
                    ok.setVisibility(android.view.View.GONE);
                } else {
                    ok.setVisibility(android.view.View.VISIBLE);
                    ok.setText(positive);
                    ok.setOnClickListener(new android.view.View.OnClickListener() {
                        @Override public void onClick(android.view.View v) { action.run(); }
                    });
                }
            }
        });
    }

    private void busy(final String msg) {
        ui.post(new Runnable() {
            @Override public void run() {
                if (isFinishing() || dlg == null) return;
                dlg.setMessage(msg);
                dlg.getButton(DialogInterface.BUTTON_POSITIVE).setVisibility(android.view.View.GONE);
                dlg.getButton(DialogInterface.BUTTON_NEGATIVE).setText("關閉");
            }
        });
    }

    static String showVersion(String v) {
        // 20261220-1530 → 2026-12-20
        if (v == null || v.length() < 8) return "（未知）";
        return v.substring(0, 4) + "-" + v.substring(4, 6) + "-" + v.substring(6, 8);
    }

    static String mb(long n) {
        return n < (1 << 20) ? String.format(Locale.ROOT, "%d KB", Math.max(1, n >> 10))
                : String.format(Locale.ROOT, "%.1f MB", n / 1048576.0);
    }

    // ── 檢查 ──

    private void check() {
        busy("正在連接薪典網站…");
        new Thread(new Runnable() {
            @Override public void run() {
                try {
                    final Plan p = makePlan(sharedDir(DictUpdate.this));
                    if (p == null) return;   // 已提示
                    plan = p;
                    if (p.items.isEmpty()) {
                        say("暫無更新\n\n當前詞表：" + showVersion(p.local) + " 版", null, null);
                        return;
                    }
                    StringBuilder sb = new StringBuilder();
                    sb.append("有新詞表：").append(showVersion(p.version)).append(" 版\n");
                    sb.append("當前詞表：").append(showVersion(p.local)).append(" 版\n");
                    if (p.note != null && !p.note.isEmpty()) sb.append("\n").append(p.note).append("\n");
                    sb.append("\n需下載 ").append(mb(p.bytes)).append("，更新後輸入法重新部署約半分鐘。");
                    say(sb.toString(), "更新", new Runnable() {
                        @Override public void run() { download(); }
                    });
                } catch (Exception e) {
                    fail(e);
                }
            }
        }, "meihui-dict-check").start();
    }

    private Plan makePlan(File shared) throws Exception {
        JSONObject m = new JSONObject(new String(get(BASE + "manifest.json?t=" + System.currentTimeMillis()), StandardCharsets.UTF_8));
        Plan p = new Plan();
        p.local = readVersion(shared);
        if (m.optInt("format", 1) > FORMAT) {
            say("網站的新詞表要新版客文輸入法才能用，請到薪典網站下載新版 App。", "去下載", new Runnable() {
                @Override public void run() {
                    startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(PAGE)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK));
                    finish();
                }
            });
            return null;
        }
        p.version = m.getString("version");
        p.note = m.optString("note", "");
        if (p.local != null && p.version.compareTo(p.local) <= 0) return p;   // 本機（含新裝的 APK）不比網站舊
        JSONArray fs = m.getJSONArray("files");
        for (int i = 0; i < fs.length(); i++) {
            JSONObject o = fs.getJSONObject(i);
            Item it = new Item();
            it.name = o.getString("name");
            it.sha = o.getString("sha256").toLowerCase(Locale.ROOT);
            it.path = o.getString("path");
            it.size = o.getLong("size");
            it.gzSize = o.optLong("gz_size", it.size);
            if (!NAME.matcher(it.name).matches() || !PATH.matcher(it.path).matches() || it.path.contains("..")
                    || it.size > MAX_FILE || it.sha.length() != 64) {
                throw new IOException("網站清單格式不對：" + it.name);
            }
            File f = new File(shared, it.name);
            if (f.isFile() && f.length() == it.size && it.sha.equals(sha256(f))) continue;
            p.items.add(it);
            p.bytes += it.gzSize;
        }
        if (p.items.isEmpty()) writeVersion(shared, p.version);   // 檔都一樣，只是版本號落後
        return p;
    }

    // ── 下載 ──

    private void download() {
        final Plan p = plan;
        if (p == null || !BUSY.compareAndSet(false, true)) return;
        busy("正在下載…");
        new Thread(new Runnable() {
            @Override public void run() {
                File shared = sharedDir(DictUpdate.this);
                File tmp = new File(shared, ".meihui_update");
                try {
                    rmrf(tmp);
                    if (!tmp.mkdirs() && !tmp.isDirectory()) throw new IOException("建不了暫存目錄");
                    long done = 0;
                    for (int i = 0; i < p.items.size(); i++) {
                        Item it = p.items.get(i);
                        done = fetch(it, new File(tmp, it.name), done, p.bytes, i + 1, p.items.size());
                    }
                    // 全部校驗通過才換上
                    for (Item it : p.items) {
                        File dst = new File(shared, it.name);
                        File src = new File(tmp, it.name);
                        if (!src.renameTo(dst)) {
                            dst.delete();
                            if (!src.renameTo(dst)) throw new IOException("換不上 " + it.name);
                        }
                    }
                    writeVersion(shared, p.version);
                    rmrf(tmp);
                    sendBroadcast(new Intent(DEPLOY).setPackage(getPackageName()));
                    say("已更新到 " + showVersion(p.version) + " 版。\n\n輸入法正在重新部署，約半分鐘後新詞生效。", null, null);
                } catch (Exception e) {
                    rmrf(tmp);
                    fail(e);
                } finally {
                    BUSY.set(false);
                }
            }
        }, "meihui-dict-download").start();
    }

    private long fetch(Item it, File out, long done, long total, int n, int count) throws Exception {
        HttpURLConnection c = open(BASE + it.path);
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        long size = 0, last = 0;
        try (InputStream raw = c.getInputStream();
             CountingStream cnt = new CountingStream(raw);
             InputStream in = new GZIPInputStream(cnt, 1 << 16);
             OutputStream os = new FileOutputStream(out)) {
            byte[] buf = new byte[1 << 16];
            int r;
            while ((r = in.read(buf)) > 0) {
                size += r;
                if (size > it.size) throw new IOException(it.name + " 比清單寫的大");
                md.update(buf, 0, r);
                os.write(buf, 0, r);
                long now = done + cnt.n;
                if (now - last > (256 << 10)) {
                    last = now;
                    busy(String.format(Locale.ROOT, "正在下載（%d／%d）\n\n%s／%s", n, count, mb(now), mb(total)));
                }
            }
            if (size != it.size || !hex(md.digest()).equals(it.sha)) {
                throw new IOException(it.name + " 校驗不符，可能沒下完");
            }
            return done + cnt.n;
        } finally {
            c.disconnect();
        }
    }

    static final class CountingStream extends java.io.FilterInputStream {
        long n;
        CountingStream(InputStream in) { super(in); }
        @Override public int read() throws IOException { int b = super.read(); if (b >= 0) n++; return b; }
        @Override public int read(byte[] b, int off, int len) throws IOException {
            int r = super.read(b, off, len);
            if (r > 0) n += r;
            return r;
        }
    }

    private void fail(Exception e) {
        String why = e instanceof java.net.UnknownHostException || e instanceof java.net.SocketTimeoutException
                || e instanceof java.net.ConnectException
                ? "連不上薪典網站，請檢查網絡後再試。"
                : "更新沒有完成，原來的詞表照常可用。";
        String detail = e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage();
        say(why + "\n\n（" + detail + "）", "重試", new Runnable() {
            @Override public void run() { check(); }
        });
    }

    // ── 工具 ──

    static File sharedDir(android.content.Context a) {
        try {   // Trime 的 DataManager.sharedDataDir（APK 資產複製到的地方）
            Object f = Class.forName("com.osfans.trime.core.data.DataManager").getField("sharedDataDir").get(null);
            if (f instanceof File) return (File) f;
        } catch (Throwable ignored) {
        }
        File base = a.getExternalFilesDir(null);
        return new File(base != null ? base : a.getFilesDir(), "shared");
    }

    static String readVersion(File shared) {
        File f = new File(shared, VERSION_FILE);
        if (!f.isFile()) return null;
        try (InputStream in = new FileInputStream(f)) {
            byte[] b = new byte[256];
            int n = in.read(b);
            if (n <= 0) return null;
            String s = new String(b, 0, n, StandardCharsets.UTF_8).trim();
            int t = s.indexOf('\t');
            s = t >= 0 ? s.substring(0, t) : s.split("\\s+")[0];
            return s.isEmpty() ? null : s;
        } catch (IOException e) {
            return null;
        }
    }

    static void writeVersion(File shared, String v) throws IOException {
        File tmp = new File(shared, VERSION_FILE + ".tmp");
        try (OutputStream os = new FileOutputStream(tmp)) {
            os.write((v + "\n").getBytes(StandardCharsets.UTF_8));
        }
        File dst = new File(shared, VERSION_FILE);
        if (!tmp.renameTo(dst)) {
            dst.delete();
            if (!tmp.renameTo(dst)) throw new IOException("寫不了版本號");
        }
    }

    static HttpURLConnection open(String url) throws IOException {
        HttpURLConnection c = (HttpURLConnection) new URL(url).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setRequestProperty("Cache-Control", "no-cache");
        c.setRequestProperty("User-Agent", "kewen-ime");
        int code = c.getResponseCode();
        if (code != 200) {
            c.disconnect();
            throw new IOException("網站回應 " + code);
        }
        return c;
    }

    static byte[] get(String url) throws IOException {
        HttpURLConnection c = open(url);
        try (InputStream in = c.getInputStream()) {
            ByteArrayOutputStream bo = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int r;
            while ((r = in.read(buf)) > 0) {
                bo.write(buf, 0, r);
                if (bo.size() > (1 << 20)) throw new IOException("清單太大");
            }
            return bo.toByteArray();
        } finally {
            c.disconnect();
        }
    }

    static String sha256(File f) {
        try (InputStream in = new FileInputStream(f)) {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[1 << 16];
            int r;
            while ((r = in.read(buf)) > 0) md.update(buf, 0, r);
            return hex(md.digest());
        } catch (Exception e) {
            return "";
        }
    }

    static String hex(byte[] b) {
        StringBuilder sb = new StringBuilder(b.length * 2);
        for (byte x : b) sb.append(String.format(Locale.ROOT, "%02x", x & 0xff));
        return sb.toString();
    }

    static void rmrf(File f) {
        File[] kids = f.listFiles();
        if (kids != null) for (File k : kids) rmrf(k);
        f.delete();
    }
}
