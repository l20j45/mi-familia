package us.l20j45.mifamilia;

import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Build;
import androidx.core.app.ActivityCompat;
import androidx.core.content.ContextCompat;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.firebase.messaging.FirebaseMessaging;

/**
 * Activa/desactiva las notificaciones nativas autohospedadas (sin Firebase):
 * un servicio en primer plano mantiene un WebSocket con el servidor familiar.
 */
@CapacitorPlugin(name = "NativePush")
public class NativePushPlugin extends Plugin {

    private static final int NOTIF_PERMISSION_REQUEST = 7401;

    @PluginMethod
    public void start(PluginCall call) {
        String serverUrl = call.getString("serverUrl", "");
        String token = call.getString("token", "");
        Integer memberId = call.getInt("memberId");
        if (serverUrl == null || serverUrl.trim().isEmpty()
                || token == null || token.trim().isEmpty() || memberId == null) {
            call.reject("Falta servidor o sesión para activar las notificaciones");
            return;
        }
        SharedPreferences prefs = getContext().getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE);
        prefs.edit()
                .putBoolean("enabled", true)
                .putString("serverUrl", serverUrl.trim())
                .putString("token", token.trim())
                .putInt("memberId", memberId)
                .apply();

        if (Build.VERSION.SDK_INT >= 33
                && ContextCompat.checkSelfPermission(getContext(), Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED) {
            if (getActivity() != null) {
                ActivityCompat.requestPermissions(
                        getActivity(),
                        new String[] { Manifest.permission.POST_NOTIFICATIONS },
                        NOTIF_PERMISSION_REQUEST);
            }
        }

        Intent intent = new Intent(getContext(), NativePushService.class);
        if (Build.VERSION.SDK_INT >= 26) {
            getContext().startForegroundService(intent);
        } else {
            getContext().startService(intent);
        }

        JSObject ret = new JSObject();
        ret.put("enabled", true);
        ret.put("notificationsAllowed", notificationsAllowed());
        call.resolve(ret);
    }

    @PluginMethod
    public void stop(PluginCall call) {
        SharedPreferences prefs = getContext().getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE);
        prefs.edit().putBoolean("enabled", false).apply();
        getContext().stopService(new Intent(getContext(), NativePushService.class));
        JSObject ret = new JSObject();
        ret.put("enabled", false);
        call.resolve(ret);
    }

    @PluginMethod
    public void status(PluginCall call) {
        SharedPreferences prefs = getContext().getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE);
        JSObject ret = new JSObject();
        ret.put("enabled", prefs.getBoolean("enabled", false));
        ret.put("running", NativePushService.isRunning());
        ret.put("notificationsAllowed", notificationsAllowed());
        call.resolve(ret);
    }

    @PluginMethod
    public void getFcmToken(PluginCall call) {
        if (Build.VERSION.SDK_INT >= 33
                && !notificationsAllowed()
                && getActivity() != null) {
            ActivityCompat.requestPermissions(
                    getActivity(),
                    new String[] { Manifest.permission.POST_NOTIFICATIONS },
                    NOTIF_PERMISSION_REQUEST);
        }
        try {
            FirebaseMessaging.getInstance().getToken().addOnCompleteListener(task -> {
                if (!task.isSuccessful()) {
                    call.reject(
                            "Firebase no está configurado en la app (agrega google-services.json): "
                                    + task.getException());
                    return;
                }
                String token = task.getResult();
                if (token == null || token.isEmpty()) {
                    call.reject("Firebase no devolvió un token");
                    return;
                }
                getContext()
                        .getSharedPreferences(NativePushService.PREFS, Context.MODE_PRIVATE)
                        .edit()
                        .putString("fcm_token", token)
                        .apply();
                JSObject ret = new JSObject();
                ret.put("token", token);
                call.resolve(ret);
            });
        } catch (Throwable e) {
            call.reject("Firebase no está configurado en la app (agrega google-services.json)");
        }
    }

    private boolean notificationsAllowed() {
        return Build.VERSION.SDK_INT < 33
                || ContextCompat.checkSelfPermission(getContext(), Manifest.permission.POST_NOTIFICATIONS)
                == PackageManager.PERMISSION_GRANTED;
    }
}
