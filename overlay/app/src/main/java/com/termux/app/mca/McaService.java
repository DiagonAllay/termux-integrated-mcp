package com.termux.app.mca;

import android.app.*;
import android.content.*;
import android.os.*;
import java.lang.Process;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.json.JSONObject;

/** Non-exported foreground service inside the Termux app and UID. */
public final class McaService extends Service {
    private static final String CHANNEL="mca_integrated";
    private static final int NOTIFICATION=4812;
    static volatile String state="{\"status\":\"stopped\"}";
    private volatile Process child;
    private volatile boolean stopping;
    private Thread worker;
    private volatile BufferedWriter control;
    private File prefix,home,assetsDir;
    private void publish(String status,String message) {
        try { state=new JSONObject().put("status",status).put("message",message).toString(); }
        catch(Exception ignored) {}
    }
    @Override public void onCreate() {
        super.onCreate();
        File files=getFilesDir();
        prefix=new File(files,"usr");
        home=new File(files,"home");
        assetsDir=new File(files,"mca-integrated-v4");
        if(Build.VERSION.SDK_INT>=26) {
            NotificationChannel c=new NotificationChannel(CHANNEL,"Mobile Control Adapter",NotificationManager.IMPORTANCE_LOW);
            getSystemService(NotificationManager.class).createNotificationChannel(c);
        }
    }
    @Override public IBinder onBind(Intent i) { return null; }
    private Notification notification() {
        int flags=PendingIntent.FLAG_UPDATE_CURRENT;
        if(Build.VERSION.SDK_INT>=23) flags|=PendingIntent.FLAG_IMMUTABLE;
        PendingIntent open=PendingIntent.getActivity(this,0,new Intent(this,McaActivity.class),flags);
        PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,McaService.class).setAction("stop"),flags);
        Notification.Builder b=Build.VERSION.SDK_INT>=26?new Notification.Builder(this,CHANNEL):new Notification.Builder(this);
        return b.setSmallIcon(android.R.drawable.stat_sys_upload).setContentTitle("Termux MCP")
            .setContentText("Adapter service active • tap to inspect").setContentIntent(open)
            .setOngoing(true).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop & disarm",stop).build();
    }
    @Override public int onStartCommand(Intent i,int flags,int id) {
        String action=i==null?"stop":i.getAction();
        if("stop".equals(action)) { requestStop(); return START_NOT_STICKY; }
        if("start".equals(action)||"setup".equals(action)) {
            if(McaProofService.cloudActive){publish("stopped","Stop and disarm cloud tools before starting the temporary tunnel.");stopSelf();return START_NOT_STICKY;}
            if(worker!=null&&worker.isAlive()) return START_NOT_STICKY;
            startForeground(NOTIFICATION,notification());
            stopping=false;
            publish("setup".equals(action)?"installing":"starting","Preparing integrated adapter…");
            worker=new Thread(()->work("setup".equals(action)),"mca-supervisor");
            worker.start();
        } else if ("arm".equals(action)||"disarm".equals(action)||"pair".equals(action)||"status".equals(action)){
            send(action);
        }
        return START_NOT_STICKY;
    }
    private synchronized void send(String command) {
        try { if(control!=null) {control.write(command);control.newLine();control.flush();} } catch(IOException ignored) {}
    }
    private void requestStop() {
        stopping=true;send("stop");
        Process p=child;
        if(p==null) {publish("stopped","No running adapter.");stopSelf();return;}
        new Thread(()->{
            try {if(!p.waitFor(9,java.util.concurrent.TimeUnit.SECONDS))p.destroy();}
            catch(InterruptedException ignored){p.destroy();}
        },"mca-stop").start();
    }
    private ProcessBuilder command(String... args) {
        ProcessBuilder b=new ProcessBuilder(args).directory(home).redirectErrorStream(true);
        Map<String,String> e=b.environment();
        e.put("PREFIX",prefix.getPath());e.put("HOME",home.getPath());
        e.put("PATH",new File(prefix,"bin").getPath()+":/system/bin");
        e.put("TMPDIR",new File(prefix,"tmp").getPath());
        e.put("SHELL",new File(prefix,"bin/bash").getPath());
        e.put("LANG","C.UTF-8");e.put("MCA_STATE_DIR",new File(home,".mca-integrated-v4").getPath());
        McaSettings config=new McaSettings(this);
        e.put("MCA_ALLOWED_TOOLS",config.allowedTools());
        e.put("MCA_ARM_MINUTES",Integer.toString(config.number("arm")));
        File preload=new File(prefix,"lib/libtermux-exec.so");
        if(preload.isFile())e.put("LD_PRELOAD",preload.getPath());
        e.remove("PYTHONHOME");e.remove("PYTHONPATH");e.remove("PYTHONSTARTUP");
        return b;
    }
    private void unpack() throws IOException {
        if(!assetsDir.isDirectory()&&!assetsDir.mkdirs()) throw new IOException("Cannot create assets directory");
        for(String name:new String[]{"mca.py","mca_full.py","remote_mcp.py","auto_remote.py","public_probe.py"}) {
            File dest=new File(assetsDir,name),tmp=File.createTempFile("mca-", ".tmp",assetsDir);
            try(InputStream in=getAssets().open("mca/"+name);OutputStream out=new FileOutputStream(tmp)) {
                byte[] bytes=new byte[8192];int n;while((n=in.read(bytes))!=-1)out.write(bytes,0,n);
            }
            if(!tmp.renameTo(dest)){tmp.delete();throw new IOException("Asset replacement failed");}
        }
    }
    private int setup(String... args)throws Exception {
        if(stopping)return -1;
        child=command(args).start();
        child.getOutputStream().close();
        // Never publish raw package-manager output or credentials.
        try(InputStream in=child.getInputStream()){byte[] b=new byte[4096];while(in.read(b)!=-1){}}
        return child.waitFor();
    }
    private void work(boolean install) {
        String stage="checking installed Termux files";
        try {
            if(!home.isDirectory()||!new File(prefix,"bin/apt-get").isFile()){
                publish("not_ready","Open a normal Termux terminal first and finish its bootstrap installation.");return;
            }
            if(install) {
                String apt=new File(prefix,"bin/apt-get").getPath();
                stage="updating package lists";
                publish("installing","Updating package lists…");
                int result=setup(apt,"update");
                if(stopping){publish("stopped","Setup cancelled.");return;}
                if(result!=0){publish("setup_failed","Package-list update exited "+result+". Run pkg update in the terminal to see the repository error.");return;}
                stage="installing dependencies";
                publish("installing","Installing Python and cloudflared…");
                result=setup(apt,"-y","--no-install-recommends","install","python","cloudflared");
                if(stopping){publish("stopped","Setup cancelled.");return;}
                if(result!=0){publish("setup_failed","Dependency installation exited "+result+". Run pkg install python cloudflared in the terminal to see the package error.");return;}
            }
            if(!new File(prefix,"bin/python").isFile()||!new File(prefix,"bin/cloudflared").isFile()){
                publish("dependency_missing","Tap Install / update required packages first.");return;
            }
            if(stopping){publish("stopped","Startup cancelled.");return;}
            stage="extracting bundled adapter";publish("starting","Extracting bundled adapter…");
            unpack();
            stage="launching Python supervisor";publish("starting","Launching Python supervisor…");
            child=command(new File(prefix,"bin/python").getPath(),"-I","-c","import sys; sys.path.insert(0,sys.argv[1]); import auto_remote; raise SystemExit(auto_remote.run())",assetsDir.getPath()).start();
            // Isolated Python mode; import only the fixed, private bundled source directory.
            control=new BufferedWriter(new OutputStreamWriter(child.getOutputStream(),StandardCharsets.UTF_8));
            if(stopping)send("stop");
            try(BufferedReader in=new BufferedReader(new InputStreamReader(child.getInputStream(),StandardCharsets.UTF_8))){
                String line;
                while((line=in.readLine())!=null){
                    if(line.length()>16384)continue;
                    try {JSONObject j=new JSONObject(line);if(j.has("status"))state=j.toString();}catch(Exception ignored){}
                }
            }
            int exit=child.waitFor();
            String last=new JSONObject(state).optString("status");
            if(stopping){publish("stopped","Stopped and disarmed.");}
            else if("ready".equals(last)||"connecting".equals(last)||"starting".equals(last)||"installing".equals(last)){
                publish("error","Supervisor exited "+exit+" during "+last+". No active connection.");
            }
        } catch(Exception e) {
            if(stopping)publish("stopped","Stopped.");
            else publish("error","Failed while "+stage+" ("+e.getClass().getSimpleName()+"). No connection verified.");
        }
        finally {
            control=null;child=null;
            new Handler(Looper.getMainLooper()).post(()->{stopForeground(true);stopSelf();});
        }
    }
    @Override public void onDestroy(){
        stopping=true;send("stop");
        Process p=child;
        if(p!=null){
            try {p.getOutputStream().close();}catch(IOException ignored){}
            new Thread(()->{try{if(!p.waitFor(9,java.util.concurrent.TimeUnit.SECONDS))p.destroy();}
                catch(InterruptedException e){p.destroy();}}).start();
        }
        super.onDestroy();
    }
}
