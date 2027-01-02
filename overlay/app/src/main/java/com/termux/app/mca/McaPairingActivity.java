package com.termux.app.mca;

import android.app.*;
import android.content.*;
import android.os.*;
import android.text.InputType;
import android.view.WindowManager;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.*;
import org.json.JSONObject;

/** Local, non-exported controls for the existing proof gateway only. */
public final class McaPairingActivity extends Activity {
    private static final ExecutorService queue=Executors.newSingleThreadExecutor();
    private final Handler ui=new Handler(Looper.getMainLooper());
    private LinearLayout body;
    private TextView status,code,endpoint;
    private Button refresh,renew,setup,copyPair,copyUrl,copySecret,reveal;
    private Switch automatic;
    private JSONObject current;
    private McaSettings settings;
    private boolean active,busy;
    private long expiresAt;
    private AlertDialog setupDialog,codeDialog;
    private final Runnable tick=new Runnable(){public void run(){
        if(!active)return;
        if(current!=null&&"available".equals(current.optString("state"))){
            long seconds=Math.max(0,(expiresAt-SystemClock.elapsedRealtime()+999)/1000);
            status.setText("Ready · "+(seconds/60)+"m "+(seconds%60)+"s remaining");
            if(seconds==0){
                closeCodeDialog();code.setText("Expired");copyPair.setEnabled(false);
                if(!busy)request(automatic.isChecked()?"auto":"status",null);
            }
        }
        ui.postDelayed(this,1000);
    }};
    private final Runnable poll=new Runnable(){public void run(){
        if(!active)return;
        if(!busy)request(automatic.isChecked()?"auto":"status",null);
        ui.postDelayed(this,settings.number("pair_poll")*1000L);
    }};
    @Override public void onCreate(Bundle state){
        super.onCreate(state);
        settings=new McaSettings(this);

        // Pairing status is capturable; raw codes appear only inside a secure dialog.
        getWindow().setStatusBarColor(0xff121820);getWindow().setNavigationBarColor(0xff121820);
        if(Build.VERSION.SDK_INT>=29)getWindow().getDecorView().setForceDarkAllowed(false);
        ScrollView scroll=new ScrollView(this);scroll.setBackgroundColor(0xff121820);
        body=new LinearLayout(this);body.setOrientation(LinearLayout.VERTICAL);
        int p=(int)(20*getResources().getDisplayMetrics().density);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(0xff121820);
        LinearLayout header=new LinearLayout(this);header.setOrientation(LinearLayout.VERTICAL);header.setBackgroundColor(0xff213243);header.setPadding(p,4,p,4);
        status=label(header,"Checking private gateway…",16);
        root.addView(header);body.setPadding(p,p,p,p);scroll.addView(body);root.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
        label("Cloud gateway pairing",24);
        label("Existing Worker + D1 · 30-tool catalog; execute only with local authorization (ping is separate)",15);
        endpoint=label("MCP URL not verified",14);
        copyUrl=button("Copy MCP URL",()->copy("mcp_url"));
        label("OAuth client ID: mca-owner\nScope: mca.probe\nClient authentication: client_secret_post",14);
        copySecret=button("Copy OAuth client secret",()->copy("client_secret"));
        label("One-time pairing code",18);
        code=label("Hidden",16);code.setSaveEnabled(false);
        reveal=button("Show private pairing code",this::showCode);
        copyPair=button("Copy pairing code",()->copy("pair"));
        label("Screenshots allowed here. The private code and setup dialogs remain protected.",14);
        automatic=new Switch(this);automatic.setText("Automatically renew expired unused codes");automatic.setTextColor(0xffeef2f7);
        automatic.setChecked(settings.bool("auto"));body.addView(automatic);
        automatic.setOnCheckedChangeListener((v,checked)->{settings.p.edit().putBoolean("auto",checked).apply();if(active&&!busy)request(checked?"auto":"status",null);});
        label("Auto-renew checks while this screen is open and again when you return. Used or locked codes require you to renew manually. Optional background renewal is managed from the dashboard. No administrator token storage.",14);
        renew=button("Renew pairing code now",()->new AlertDialog.Builder(this).setTitle("Generate a new code?")
          .setMessage("The previous code will stop working. Existing OAuth tokens, client secret, Worker and D1 stay unchanged.")
          .setPositiveButton("Renew",(d,w)->request("manual",null)).setNegativeButton("Cancel",null).show());
        refresh=button("Check gateway status",()->request(automatic.isChecked()?"auto":"status",null));
        setup=button("Enable / upgrade existing gateway",this::showSetup);
        label("If not enabled yet, enter your Cloudflare account ID and existing API token once. The token is used only for the existing proof Worker upgrade, then discarded.",14);
        button("Temporary connection-test credentials",()->startActivity(new Intent(this,McaTestCredentialsActivity.class)));
        button("Back to MCP controls",this::finish);
        render();
    }
    private TextView label(String value,int sp){return label(body,value,sp);}
    private TextView label(LinearLayout parent,String value,int sp){
        TextView t=new TextView(this);t.setText(value);t.setTextColor(0xffeef2f7);t.setTextSize(sp);t.setPadding(0,10,0,8);parent.addView(t);return t;
    }
    private Button button(String text,Runnable action){
        Button b=new Button(this);b.setAllCaps(false);b.setText(text);b.setOnClickListener(v->action.run());body.addView(b);return b;
    }
    private void copy(String key){
        if(current==null||!current.optBoolean("ok"))return;
        if("pair".equals(key)&&SystemClock.elapsedRealtime()>=expiresAt)return;
        String value=current.optString(key);if(value.isEmpty())return;
        ClipboardManager c=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
        if(c==null)return;
        ClipData clip=ClipData.newPlainText("Private gateway detail",value);
        PersistableBundle extras=new PersistableBundle();extras.putBoolean("android.content.extra.IS_SENSITIVE",true);
        clip.getDescription().setExtras(extras);c.setPrimaryClip(clip);
        Toast.makeText(this,"Copied. Paste only into the trusted setup page.",Toast.LENGTH_SHORT).show();
    }
    private void closeCodeDialog(){
        if(codeDialog!=null)codeDialog.dismiss();
    }
    private void showCode(){
        if(!active||busy||current==null||!current.optBoolean("ok")||
           !"available".equals(current.optString("state"))||SystemClock.elapsedRealtime()>=expiresAt)return;
        String value=current.optString("pair");
        if(!value.matches("[0-9a-f]{64}"))return;
        closeCodeDialog();
        TextView secret=new TextView(this);
        secret.setTextSize(16);secret.setPadding(32,20,32,20);
        secret.setSaveEnabled(false);secret.setFreezesText(false);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Private pairing code")
            .setView(secret).setPositiveButton("Close",null).create();
        if(d.getWindow()==null)return;
        // Set screenshot protection before putting any secret into this separate window.
        d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        secret.setText(value);codeDialog=d;
        d.setOnDismissListener(x->{secret.setText("");if(codeDialog==d)codeDialog=null;});
        d.show();
    }
    private void showSetup(){
        LinearLayout fields=new LinearLayout(this);fields.setOrientation(LinearLayout.VERTICAL);
        int p=(int)(16*getResources().getDisplayMetrics().density);fields.setPadding(p,0,p,0);
        EditText account=new EditText(this),token=new EditText(this);
        account.setHint("Cloudflare account ID");account.setText(settings.account());account.setSingleLine(true);account.setSaveEnabled(false);
        token.setHint("Cloudflare API token");token.setSingleLine(true);token.setSaveEnabled(false);
        token.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        fields.addView(account);fields.addView(token);
        AlertDialog d=new AlertDialog.Builder(this).setTitle("Enable on existing gateway")
            .setMessage("Updates the existing Worker and adds the bounded V4.8 relay tables to the existing D1. No new database or paid plan. Tools remain disarmed until enabled locally. Do not share the token.")
            .setView(fields).setPositiveButton("Verify & upgrade",(x,w)->{
                try{
                    JSONObject input=new JSONObject().put("account",account.getText().toString().trim()).put("token",token.getText().toString().trim());
                    if(account.getText().toString().trim().matches("[0-9A-Fa-f]{32}"))settings.p.edit().putString("account",account.getText().toString().trim()).apply();
                    token.setText("");account.setText("");request("install",input);
                }catch(Exception ignored){}
            }).setNegativeButton("Cancel",null).create();
        if(d.getWindow()==null)return;
        d.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);setupDialog=d;
        d.setOnDismissListener(x->{token.setText("");account.setText("");setupDialog=null;});d.show();
    }
    private void request(String mode,JSONObject extras){
        if(busy||!active)return;
        busy=true;closeCodeDialog();current=null;expiresAt=0;render();status.setText("install".equals(mode)?"Verifying and upgrading existing Worker…":"Checking gateway…");
        final JSONObject input=extras==null?new JSONObject():extras;
        try{input.put("mode",mode);}catch(Exception ignored){}
        queue.execute(()->{
            JSONObject result;
            try{result=execute(input);}catch(Exception e){
                result=new JSONObject();try{result.put("ok",false).put("error","LOCAL_HELPER_FAILED");}catch(Exception ignored){}
            }finally{input.remove("token");input.remove("account");}
            final JSONObject answer=result;
            ui.post(()->{
                busy=false;if(isFinishing()||isDestroyed()||!active)return;
                current=answer;expiresAt=SystemClock.elapsedRealtime()+1000L*answer.optInt("seconds",0);render();
            });
        });
    }
    private JSONObject execute(JSONObject input)throws Exception{
        return McaGatewayClient.execute(this,input);
    }
    private void render(){
        boolean ok=current!=null&&current.optBoolean("ok"),ready=ok&&"available".equals(current.optString("state"))&&SystemClock.elapsedRealtime()<expiresAt;
        endpoint.setText(ok?current.optString("mcp_url"):"MCP URL not verified");
        if(ok){
            String state=current.optString("state");
            status.setText(ready?"Ready · code available":"Pairing: "+state+" · "+("used".equals(state)?"already consumed; renew only if reconnecting":"renew to obtain a new code"));
        }else if(current!=null){
            String error=current.optString("error","UNKNOWN");
            status.setText("GATEWAY_UPGRADE_REQUIRED".equals(error)?"One-time gateway upgrade required":"Not verified · "+McaLogs.safe(error));
        }
        code.setText(ready?"••••••••••••••••":"No available code");
        copyPair.setEnabled(ready&&!busy);reveal.setEnabled(ready&&!busy);copyUrl.setEnabled(ok&&!busy);copySecret.setEnabled(ok&&!busy);
        refresh.setEnabled(!busy);renew.setEnabled(ok&&!busy);
        setup.setEnabled(!busy);automatic.setEnabled(!busy);
    }
    @Override protected void onResume(){super.onResume();active=true;ui.post(tick);ui.post(poll);}
    @Override protected void onPause(){active=false;ui.removeCallbacks(tick);ui.removeCallbacks(poll);closeCodeDialog();current=null;expiresAt=0;render();if(setupDialog!=null)setupDialog.dismiss();super.onPause();}
}
