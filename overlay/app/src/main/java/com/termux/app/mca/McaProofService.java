package com.termux.app.mca;

import android.app.*;
import android.content.*;
import android.os.*;
import org.json.JSONObject;
import org.json.JSONArray;
import java.io.File;
import java.security.SecureRandom;
import java.util.*;

/** An explicitly started foreground listener for one fixed proof only. Never arms tools. */
public final class McaProofService extends Service {
    private static final String CHANNEL="mca_phone_proof";
    private static final int NOTIFICATION=4816;
    static volatile boolean running=false;
    static volatile boolean cloudActive=false;
    static volatile boolean directActive=false;
    static volatile int toolResults=0;
    static volatile long cloudUntil=0;
    private static volatile McaProofService activeCloud;
    private volatile boolean extensionRequested;
    // Non-secret observation of the exact lease, used only by the configuration guide.
    private volatile Set<String> confirmedTools=Collections.emptySet();
    static final class SessionView {
        final String auth; final boolean direct,nativeScoped,nativeReadOnly;
        final Set<String> tools; final long seconds;
        SessionView(McaProofService service,long seconds){
            this.auth=service.cloudAuth;this.direct=service.directMode;
            this.nativeScoped=!service.androidPackage.isEmpty();this.nativeReadOnly=service.androidReadOnly;
            this.tools=service.confirmedTools;this.seconds=seconds;
        }
    }
    static SessionView confirmedSession(){
        McaProofService s=activeCloud;
        long remaining=cloudUntil-SystemClock.elapsedRealtime();
        if(s==null||!running||!cloudActive||s.stopping||remaining<=0)return null;
        SessionView view=new SessionView(s,(remaining+999)/1000);
        return activeCloud==s&&!s.stopping&&running?view:null;
    }
    private String cloudSession;
    private String cloudAuth;
    private boolean directMode;
    private String androidPackage="";
    private boolean androidReadOnly=true;
    static volatile String status="Stopped";
    static volatile int acknowledgements=0;
    private volatile boolean stopping;
    private Thread worker;
    private McaSettings settings;
    @Override public void onCreate(){super.onCreate();settings=new McaSettings(this);
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(nm!=null)nm.createNotificationChannel(new NotificationChannel(CHANNEL,"MCA phone proof listener",NotificationManager.IMPORTANCE_LOW));
    }
    @Override public IBinder onBind(Intent i){return null;}
    private Notification notification(){
        int flags=PendingIntent.FLAG_UPDATE_CURRENT|PendingIntent.FLAG_IMMUTABLE;
        PendingIntent open=PendingIntent.getActivity(this,1,new Intent(this,McaDashboardActivity.class),flags);
        PendingIntent stop=PendingIntent.getService(this,2,new Intent(this,McaProofService.class).setAction("stop"),flags);
        return new Notification.Builder(this,CHANNEL).setSmallIcon(android.R.drawable.stat_sys_upload)
            .setContentTitle(cloudActive?(directMode?"MCA DIRECT commands armed":"MCA cloud tools armed"):"MCA phone proof listener").setContentText(cloudActive?(directMode?"Direct commands · full Termux permissions · stop to disarm":"Timed local permission • stop to disarm"):"Harmless challenge only • tap to manage")
            .setContentIntent(open).setOngoing(true).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop listener",stop).build();
    }
    static void start(Context c){try{c.startForegroundService(new Intent(c,McaProofService.class).setAction("start"));}catch(Exception e){status="Android blocked service start";}}
    static void startCloud(Context c,String auth,String pkg,boolean ro,boolean direct){try{c.startForegroundService(new Intent(c,McaProofService.class).setAction("start_tools").putExtra("auth",auth).putExtra("native_package",pkg).putExtra("native_readonly",ro).putExtra("direct_commands",direct));}catch(Exception e){status="Android blocked cloud service start";}}
    // Only the owner-facing dashboard confirmation calls this. No Intent action,
    // boot receiver, remote tool or timer can request a renewal.
    static McaProofService extensionTarget(){
        McaProofService service=activeCloud;
        return service!=null&&running&&cloudActive&&!service.stopping&&!service.extensionRequested&&SystemClock.elapsedRealtime()<cloudUntil?service:null;
    }
    static boolean requestExtension(McaProofService expected){
        if(expected==null||extensionTarget()!=expected)return false;
        expected.extensionRequested=true;
        return true;
    }
    static void stop(Context c){c.stopService(new Intent(c,McaProofService.class));}
    private void publish(String s){
        if(!s.equals(status))McaLogs.add(this,s);
        status=s;
    }
    @Override public int onStartCommand(Intent i,int flags,int startId){
        if(i==null||"stop".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
        boolean cloud="start_tools".equals(i.getAction());
        if(!"start".equals(i.getAction())&&!cloud){stopSelf();return START_NOT_STICKY;}
        if(worker!=null&&worker.isAlive())return START_NOT_STICKY;
        if(cloudActive){publish("Previous cloud session stopping");stopSelf();return START_NOT_STICKY;}
        if(cloud){
            cloudAuth=i.getStringExtra("auth");
            directMode=i.getBooleanExtra("direct_commands",false);
            if(directMode&&(settings.bool("readonly")||!Arrays.asList(settings.allowedTools().split(",")).containsAll(Arrays.asList("termux_request_command","termux_command_result")))){
                publish("Direct mode requires both command tools and write permission");stopSelf();return START_NOT_STICKY;
            }
            androidPackage=i.getStringExtra("native_package");if(androidPackage==null)androidPackage="";
            androidReadOnly=i.getBooleanExtra("native_readonly",true)||settings.bool("readonly");
            if(!androidPackage.isEmpty()&&(!McaAndroidService.connected()||!McaAndroidService.validScope(this,androidPackage))){
                publish("Enable accessibility and choose an app scope first");stopSelf();return START_NOT_STICKY;
            }
            String tunnel=new JSONObjectSafe(McaService.state).status;
            if(!Arrays.asList("stopped","error","dependency_missing","setup_failed","failed").contains(tunnel)||!Arrays.asList("key","oauth").contains(cloudAuth)){
                publish("Stop temporary tunnel before arming cloud tools");stopSelf();return START_NOT_STICKY;
            }
            byte[] random=new byte[32];new SecureRandom().nextBytes(random);StringBuilder b=new StringBuilder();
            for(byte item:random)b.append(String.format(Locale.US,"%02x",item&255));
            cloudSession=b.toString();
        }
        cloudActive=cloud;toolResults=0;
        try{startForeground(NOTIFICATION,notification());}catch(Exception e){publish("Foreground notification unavailable");stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(nm==null||!nm.areNotificationsEnabled()||nm.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE){
            publish("Allow proof listener notifications first");stopSelf();return START_NOT_STICKY;
        }
        stopping=false;running=true;acknowledgements=0;publish("Starting");
        worker=new Thread(cloud?this::listenCloud:this::listen,"mca-proof-listener");worker.start();return START_NOT_STICKY;
    }
    private static final class JSONObjectSafe {
        final String status;
        JSONObjectSafe(String raw){String v="unknown";try{v=new JSONObject(raw).optString("status","unknown");}catch(Exception ignored){}status=v;}
    }
    private JSONObject request(String mode)throws Exception{
        JSONObject result=McaGatewayClient.execute(this,new JSONObject().put("mode",mode));
        return result;
    }
    private void waitSeconds(int seconds)throws InterruptedException{Thread.sleep(seconds*1000L);}
    private void deleteCloudLease(){
        if(cloudSession!=null)new File(getFilesDir(),"home/.mobile-control-adapter/cloud-lease.json").delete();
    }
    private JSONObject cloudRequest(String mode)throws Exception{
        return McaGatewayClient.execute(this,new JSONObject().put("mode",mode).put("session",cloudSession));
    }
    private void listenCloud(){
        try{
            int seconds=settings.number("arm")*60;
            JSONArray tools=new JSONArray();
            for(String name:settings.allowedTools().split(","))if(!name.isEmpty()&&!"mobile_ping".equals(name))tools.put(name);
            if(!androidPackage.isEmpty()){
                for(String name:McaAndroidService.TOOLS)if(!androidReadOnly||Arrays.asList("android_read_screen","android_screenshot","android_device_status").contains(name))tools.put(name);
            }
            if(tools.length()==0){publish("No extended cloud tools permitted");return;}
            cloudUntil=SystemClock.elapsedRealtime()+seconds*1000L;
            JSONObject started=McaGatewayClient.execute(this,new JSONObject().put("mode","cloud_start").put("session",cloudSession).put("auth",cloudAuth).put("seconds",seconds).put("tools",tools).put("command_mode",directMode?"direct":"manual").put("direct_confirm",directMode?"LOCAL_DIRECT_ARM":""));
            if(!started.optBoolean("ok")){publish("Cloud arm not verified · "+McaLogs.safe(started.optString("error")));return;}
            if(!androidPackage.isEmpty())McaAndroidService.arm(cloudSession,androidPackage,androidReadOnly);
            Set<String> granted=new LinkedHashSet<>();
            for(int i=0;i<tools.length();i++)granted.add(tools.getString(i));
            confirmedTools=Collections.unmodifiableSet(granted);
            activeCloud=this;directActive=directMode;
            publish("Cloud tools armed ("+cloudAuth+") · "+(directMode?"DIRECT commands":"manual commands")+(androidPackage.isEmpty()?"":" · native local approvals"));
            while(!stopping&&!Thread.currentThread().isInterrupted()&&SystemClock.elapsedRealtime()<cloudUntil){
                if(!settings.eligible(this)){publish("Network changed · cloud tools disarmed");break;}
                if(extensionRequested){
                    try{
                        JSONObject extended=McaGatewayClient.execute(this,new JSONObject().put("mode","cloud_extend").put("session",cloudSession).put("confirm","EXTEND"));
                        if(stopping||Thread.currentThread().isInterrupted()||SystemClock.elapsedRealtime()>=cloudUntil)break;
                        int remaining=extended.optInt("seconds_remaining",0);
                        if(extended.optBoolean("ok")&&remaining>0&&remaining<=300){
                            cloudUntil=Math.max(cloudUntil,SystemClock.elapsedRealtime()+Math.max(0,remaining-1)*1000L);
                            publish("Cloud tools armed ("+cloudAuth+") · "+(directMode?"DIRECT commands":"manual commands")+" · session extended");
                        }else publish("Cloud extension not verified · "+McaLogs.safe(extended.optString("error","LOCAL_EXTENSION_FAILED")));
                    }catch(InterruptedException e){throw e;}
                    catch(Exception e){publish("Cloud extension not verified · local helper failed");}
                    finally{extensionRequested=false;}
                }
                if(stopping||SystemClock.elapsedRealtime()>=cloudUntil)break;
                // Preserve the original phone ping round-trip; poll extended jobs separately.
                JSONObject ping=request("probe");
                if(!ping.optBoolean("ok")){publish("Proof unavailable · cloud tools disarmed");break;}
                if(ping.optBoolean("acknowledged")){acknowledgements++;McaLogs.add(this,"Phone proof acknowledged");}
                if(stopping||SystemClock.elapsedRealtime()>=cloudUntil)break;
                JSONObject result=cloudRequest("cloud_poll");
                if(result.has("native_job")){
                    JSONObject job=result.getJSONObject("native_job");
                    if(androidPackage.isEmpty()||!Arrays.asList(McaAndroidService.TOOLS).contains(job.optString("name"))){publish("Unexpected native job · disarmed");break;}
                    JSONObject nativeResult=McaAndroidService.execute(job,cloudSession);
                    if(stopping||SystemClock.elapsedRealtime()>=cloudUntil)break;
                    result=McaGatewayClient.execute(this,new JSONObject().put("mode","cloud_native_result").put("session",cloudSession).put("job",job).put("result",nativeResult));
                }
                if(!result.optBoolean("ok")){publish("Cloud tools disarmed · "+McaLogs.safe(result.optString("error")));break;}
                if(result.optBoolean("completed")){toolResults++;McaLogs.add(this,result.optBoolean("tool_error")?"Cloud tool returned error":"Cloud tool returned result");}
                waitSeconds(Math.max(1,settings.number("proof_poll")));
            }
        }catch(InterruptedException ignored){}catch(Exception e){publish("Cloud tools stopped · local helper failed");}
        finally{
            // Disarm before any network cleanup. Stop/revoke never auto-rearms.
            if(activeCloud==this)activeCloud=null;extensionRequested=false;directActive=false;
            McaAndroidService.disarm();deleteCloudLease();cloudUntil=0;
            Thread.interrupted();
            try{cloudRequest("cloud_stop");}catch(Exception ignored){}
            cloudActive=false;running=false;
            if(!stopping&&status.startsWith("Cloud tools armed"))publish("Cloud lease ended · disarmed");
            new Handler(Looper.getMainLooper()).post(()->stopSelf());
        }
    }
    private void listen(){
        long nextRenew=0;
        try{
            while(!stopping&&!Thread.currentThread().isInterrupted()){
                if(!settings.eligible(this)){
                    publish("Waiting for eligible network");
                    if(!settings.bool("reconnect"))break;
                    waitSeconds(settings.number("retry"));continue;
                }
                JSONObject p;
                try{p=request("probe");}
                catch(InterruptedException e){throw e;}
                catch(Exception ignored){p=McaGatewayClient.error("LOCAL_HELPER_FAILED");}
                if(stopping)break;
                if(p.optBoolean("ok")){
                    publish("Listening (fixed proof only)");
                    if(p.optBoolean("acknowledged")){acknowledgements++;McaLogs.add(this,"Phone proof acknowledged");}
                    if(settings.bool("background_renew")&&settings.bool("auto")&&SystemClock.elapsedRealtime()>=nextRenew){
                        nextRenew=SystemClock.elapsedRealtime()+settings.number("pair_poll")*1000L;
                        try{
                            JSONObject pair=request("auto");
                            if(!pair.optBoolean("ok"))McaLogs.add(this,"Background pairing check not verified");
                            // No raw code or credential is retained by this service.
                        }catch(InterruptedException e){throw e;}catch(Exception ignored){McaLogs.add(this,"Background pairing check failed");}
                    }
                    waitSeconds(settings.number("proof_poll"));
                }else{
                    publish("Probe unavailable · "+McaLogs.safe(p.optString("error","NOT_VERIFIED")));
                    if(!settings.bool("reconnect"))break;
                    waitSeconds(settings.number("retry"));
                }
            }
        }catch(InterruptedException ignored){}finally{
            running=false;
            if(!stopping)publish("Listener stopped");
            new Handler(Looper.getMainLooper()).post(()->stopSelf());
        }
    }
    @Override public void onDestroy(){
        stopping=true;running=false;if(activeCloud==this)activeCloud=null;extensionRequested=false;directActive=false;McaAndroidService.disarm();deleteCloudLease();Thread t=worker;if(t!=null)t.interrupt();stopForeground(true);
        if(worker!=null&&!"Listener stopped".equals(status))publish("Stopped");
        if(worker==null)cloudActive=false;
        super.onDestroy();
    }
}
