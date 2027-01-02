package com.termux.app.mca;

import android.app.Activity;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import org.json.JSONObject;

/** Opt-in, short-lived test-only display. No writes, intent secrets, or administrator credentials. */
public final class McaTestCredentialsActivity extends Activity {
    private static final long MAX_REVEAL_MS=60000;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private TextView details, status;
    private Button reveal;
    private boolean resumed;
    private long deadline;
    private final Runnable tick=new Runnable(){
        @Override public void run(){
            if(!resumed||deadline==0)return;
            long remaining=deadline-SystemClock.elapsedRealtime();
            if(remaining<=0){sealAndClose();return;}
            status.setText("Screenshot-enabled test view · "+((remaining+999)/1000)+"s remaining");
            ui.postDelayed(this,250);
        }
    };
    @Override public void onCreate(Bundle saved){
        super.onCreate(saved);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        getWindow().setStatusBarColor(0xff121820);
        getWindow().setNavigationBarColor(0xff121820);
        ScrollView scroll=new ScrollView(this);scroll.setBackgroundColor(0xff121820);
        scroll.setSaveEnabled(false);
        LinearLayout body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);
        body.setSaveEnabled(false);
        int p=(int)(20*getResources().getDisplayMetrics().density);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(0xff121820);root.setSaveEnabled(false);
        LinearLayout header=new LinearLayout(this);header.setOrientation(LinearLayout.VERTICAL);header.setBackgroundColor(0xff213243);header.setPadding(p,4,p,4);
        status=add(header,"Protected · no credentials displayed",16);
        root.addView(header);body.setPadding(p,p,p,p);scroll.addView(body);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
        add(body,"One-time connection test",24);
        add(body,"Only the OAuth client secret and one-time pairing code may be revealed. A screenshot can be copied by other people or apps. Keep it private; rotate both after the test. This does not enable any device tools.",15);
        details=add(body,"",14);
        details.setTextIsSelectable(false);
        reveal=new Button(this);reveal.setAllCaps(false);reveal.setText("Reveal for up to 60 seconds");
        reveal.setOnClickListener(v->load());body.addView(reveal);
        Button close=new Button(this);close.setAllCaps(false);close.setText("Hide and close");
        close.setOnClickListener(v->sealAndClose());body.addView(close);
    }
    private TextView add(LinearLayout body,String value,int size){
        TextView t=new TextView(this);t.setText(value);t.setTextColor(0xffeef2f7);
        t.setTextSize(size);t.setPadding(0,10,0,8);
        t.setSaveEnabled(false);t.setFreezesText(false);
        if(android.os.Build.VERSION.SDK_INT>=26)t.setImportantForAutofill(android.view.View.IMPORTANT_FOR_AUTOFILL_NO);
        body.addView(t);return t;
    }
    private void load(){
        if(!resumed||deadline!=0)return;
        reveal.setEnabled(false);status.setText("Checking existing pairing status…");
        new Thread(()->{
            JSONObject out;
            try{out=McaGatewayClient.execute(this,new JSONObject().put("mode","status"));}
            catch(Exception e){out=McaGatewayClient.error("LOCAL_HELPER_FAILED");}
            final JSONObject result=out;
            ui.post(()->{
                if(!resumed||isFinishing()||isDestroyed())return;
                String secret=result.optString("client_secret"),pair=result.optString("pair"),url=result.optString("mcp_url");
                long remaining=result.optInt("seconds",0)*1000L;
                if(!result.optBoolean("ok")||!"available".equals(result.optString("state"))||
                   !secret.matches("[0-9a-f]{64}")||!pair.matches("[0-9a-f]{64}")||
                   !url.matches("https://termux-mca-gateway-[0-9a-f]{16}\\.[a-z0-9-]+\\.workers\\.dev/mcp")||remaining<=1000){
                    status.setText("No verified available code. Return to pairing, check status and renew if needed.");
                    reveal.setEnabled(true);return;
                }
                deadline=SystemClock.elapsedRealtime()+Math.min(MAX_REVEAL_MS,remaining-1000);
                details.setText("MCP URL\n"+url+"\n\nOAuth client ID\nmca-owner\n\nOAuth client secret\n"+secret+
                    "\n\nScope\nmca.probe\n\nOne-time pairing code\n"+pair);
                result.remove("client_secret");result.remove("pair");
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
                ui.post(tick);
            });
        },"mca-test-credentials").start();
    }
    private void sealAndClose(){
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        ui.removeCallbacks(tick);deadline=0;
        if(details!=null)details.setText("");
        finish();
    }
    @Override protected void onResume(){super.onResume();resumed=true;}
    @Override protected void onPause(){resumed=false;sealAndClose();super.onPause();}
}
