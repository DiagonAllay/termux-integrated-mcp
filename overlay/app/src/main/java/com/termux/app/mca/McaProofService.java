package com.termux.app.mca;

import android.app.*;
import android.content.*;
import android.os.*;
import org.json.JSONObject;

/** An explicitly started foreground listener for one fixed proof only. Never arms tools. */
public final class McaProofService extends Service {
    private static final String CHANNEL="mca_phone_proof";
    private static final int NOTIFICATION=4816;
    static volatile boolean running=false;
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
            .setContentTitle("MCA phone proof listener").setContentText("Harmless challenge only • tap to manage")
            .setContentIntent(open).setOngoing(true).addAction(android.R.drawable.ic_menu_close_clear_cancel,"Stop listener",stop).build();
    }
    static void start(Context c){try{c.startForegroundService(new Intent(c,McaProofService.class).setAction("start"));}catch(Exception e){status="Android blocked service start";}}
    static void stop(Context c){c.stopService(new Intent(c,McaProofService.class));}
    private void publish(String s){
        if(!s.equals(status))McaLogs.add(this,s);
        status=s;
    }
    @Override public int onStartCommand(Intent i,int flags,int startId){
        if(i==null||"stop".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
        if(!"start".equals(i.getAction())){stopSelf();return START_NOT_STICKY;}
        if(worker!=null&&worker.isAlive())return START_NOT_STICKY;
        try{startForeground(NOTIFICATION,notification());}catch(Exception e){publish("Foreground notification unavailable");stopSelf();return START_NOT_STICKY;}
        NotificationManager nm=getSystemService(NotificationManager.class);
        if(nm==null||!nm.areNotificationsEnabled()||nm.getNotificationChannel(CHANNEL).getImportance()==NotificationManager.IMPORTANCE_NONE){
            publish("Allow proof listener notifications first");stopSelf();return START_NOT_STICKY;
        }
        stopping=false;running=true;acknowledgements=0;publish("Starting");
        worker=new Thread(this::listen,"mca-proof-listener");worker.start();return START_NOT_STICKY;
    }
    private JSONObject request(String mode)throws Exception{
        JSONObject result=McaGatewayClient.execute(this,new JSONObject().put("mode",mode));
        return result;
    }
    private void waitSeconds(int seconds)throws InterruptedException{Thread.sleep(seconds*1000L);}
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
        stopping=true;running=false;Thread t=worker;if(t!=null)t.interrupt();stopForeground(true);
        if("Starting".equals(status)||status.startsWith("Listening"))publish("Stopped");
        super.onDestroy();
    }
}
