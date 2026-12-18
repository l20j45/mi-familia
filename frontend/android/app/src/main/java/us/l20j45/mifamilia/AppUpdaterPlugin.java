package us.l20j45.mifamilia;

import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Build;
import android.provider.Settings;
import androidx.core.content.FileProvider;
import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.security.MessageDigest;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/** Descarga la APK nueva al cache de la app y abre el instalador de Android. */
@CapacitorPlugin(name = "AppUpdater")
public class AppUpdaterPlugin extends Plugin {

    @PluginMethod
    public void downloadAndInstall(PluginCall call) {
        String url = call.getString("url", "");
        if (url == null || url.trim().isEmpty()) {
            call.reject("Falta la URL de la actualización");
            return;
        }
        if (Build.VERSION.SDK_INT >= 26) {
            if (!getContext().getPackageManager().canRequestPackageInstalls()) {
                try {
                    Intent settings = new Intent(
                            Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                            Uri.parse("package:" + getContext().getPackageName()));
                    settings.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                    getContext().startActivity(settings);
                } catch (Exception ignored) {
                }
                call.reject("Permite instalar apps desconocidas para Mi Familia en Ajustes y vuelve a pulsar «Descargar e instalar».");
                return;
            }
        }
        String shaInput = call.getString("sha256", "");
        final String expectedSha = shaInput == null ? "" : shaInput.trim().toLowerCase();
        if (expectedSha.isEmpty()) {
            call.reject("El servidor no publicó la huella de la actualización");
            return;
        }
        final String finalUrl = url.trim();
        new Thread(() -> {
            File apkFile = null;
            try {
                File dir = new File(getContext().getCacheDir(), "updates");
                if (!dir.exists()) dir.mkdirs();
                apkFile = new File(dir, "mi-familia-update.apk");
                if (apkFile.exists()) apkFile.delete();
                OkHttpClient client = new OkHttpClient.Builder().build();
                Request request = new Request.Builder().url(finalUrl).build();
                Response response = client.newCall(request).execute();
                if (!response.isSuccessful() || response.body() == null) {
                    throw new Exception("El servidor respondió " + response.code());
                }
                try (InputStream in = response.body().byteStream();
                     FileOutputStream out = new FileOutputStream(apkFile)) {
                    byte[] buffer = new byte[16 * 1024];
                    int read;
                    while ((read = in.read(buffer)) != -1) {
                        out.write(buffer, 0, read);
                    }
                    out.flush();
                }
                String actualSha = sha256Hex(apkFile);
                if (!actualSha.equals(expectedSha)) {
                    apkFile.delete();
                    throw new Exception("la descarga no coincide con la huella publicada");
                }
                final File downloaded = apkFile;
                getActivity().runOnUiThread(() -> {
                    try {
                        Uri uri = FileProvider.getUriForFile(
                                getContext(),
                                getContext().getPackageName() + ".fileprovider",
                                downloaded);
                        Intent intent = new Intent(Intent.ACTION_VIEW);
                        intent.setDataAndType(uri, "application/vnd.android.package-archive");
                        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
                        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                        getContext().startActivity(intent);
                        JSObject ret = new JSObject();
                        ret.put("downloaded", true);
                        call.resolve(ret);
                    } catch (Exception e) {
                        call.reject("No se pudo abrir el instalador: " + e.getMessage());
                    }
                });
            } catch (Exception e) {
                if (apkFile != null && apkFile.exists()) apkFile.delete();
                call.reject("No se pudo descargar la actualización: " + e.getMessage());
            }
        }).start();
    }

    private static String sha256Hex(File file) throws Exception {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (FileInputStream in = new FileInputStream(file)) {
            byte[] buffer = new byte[16 * 1024];
            int read;
            while ((read = in.read(buffer)) != -1) {
                digest.update(buffer, 0, read);
            }
        }
        StringBuilder hex = new StringBuilder();
        for (byte b : digest.digest()) {
            hex.append(String.format("%02x", b));
        }
        return hex.toString();
    }
}
