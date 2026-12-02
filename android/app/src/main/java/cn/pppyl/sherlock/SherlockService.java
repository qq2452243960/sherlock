package cn.pppyl.sherlock;

import android.app.*;
import android.content.Intent;
import android.os.*;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import org.json.JSONObject;

public final class SherlockService extends Service {
    public static volatile String url = "", token = "", error = "";
    private static volatile boolean starting;
    private PowerManager.WakeLock wake;
    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent != null && "STOP".equals(intent.getAction())) {
            stopSelf(); return START_NOT_STICKY;
        }
        NotificationManager notifications = getSystemService(NotificationManager.class);
        if (Build.VERSION.SDK_INT >= 26) notifications.createNotificationChannel(new NotificationChannel("tasks", "搜索服务", NotificationManager.IMPORTANCE_LOW));
        PendingIntent open = PendingIntent.getActivity(this, 0, new Intent(this, MainActivity.class), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        PendingIntent stop = PendingIntent.getService(this, 1, new Intent(this, SherlockService.class).setAction("STOP"), PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder notice = Build.VERSION.SDK_INT >= 26 ? new Notification.Builder(this, "tasks") : new Notification.Builder(this);
        startForeground(1, notice.setContentTitle("Sherlock 运行中").setContentText("用户名搜索在本机运行，点击返回")
                .setSmallIcon(android.R.drawable.ic_menu_recent_history).setContentIntent(open).setOngoing(true)
                .addAction(new Notification.Action.Builder(null, "停止搜索服务", stop).build()).build());
        if (!starting) {
            starting = true; error = "";
            wake = ((PowerManager) getSystemService(POWER_SERVICE)).newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "Sherlock:tasks");
            wake.acquire();
            new Thread(() -> {
                try {
                    if (!Python.isStarted()) Python.start(new AndroidPlatform(this));
                    JSONObject result = new JSONObject(Python.getInstance().getModule("sherlock_web").callAttr("start", getFilesDir().getAbsolutePath()).toString());
                    token = result.getString("token"); url = result.getString("url");
                } catch (Exception failure) {
                    String detail = failure.getMessage();
                    if (detail != null && detail.length() > 300) detail = detail.substring(0, 300);
                    error = "本机服务启动失败：" + failure.getClass().getSimpleName() + (detail == null || detail.isEmpty() ? "" : "：" + detail) + "。请截图发我。";
                    starting = false;
                    if (wake != null && wake.isHeld()) wake.release();
                    android.util.Log.e("Sherlock", "Startup failed", failure);
                }
            }, "sherlock-start").start();
        }
        return START_STICKY;
    }
    @Override public IBinder onBind(Intent intent) { return null; }
    @Override public void onDestroy() {
        url = ""; token = ""; starting = false;
        if (wake != null && wake.isHeld()) wake.release();
        stopForeground(true);
        super.onDestroy();
        new Thread(() -> {
            try { if (Python.isStarted()) Python.getInstance().getModule("sherlock_web").callAttr("stop"); }
            finally { android.os.Process.killProcess(android.os.Process.myPid()); }
        }, "sherlock-stop").start();
    }
}
