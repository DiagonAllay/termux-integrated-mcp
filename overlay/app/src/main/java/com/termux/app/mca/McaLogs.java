package com.termux.app.mca;
import android.content.*;
import java.text.SimpleDateFormat;
import java.util.*;
final class McaLogs {
    private static final String PREF="mca_redacted_events";
    static String safe(String s){return s!=null&&s.length()<=120&&s.matches("[A-Za-z0-9_ :.,·()/-]+")?s:"NOT_VERIFIED";}
    static synchronized void add(Context c,String text){
        String line=new SimpleDateFormat("yyyy-MM-dd HH:mm:ss",Locale.US).format(new Date())+"  "+safe(text);
        SharedPreferences p=c.getSharedPreferences(PREF,Context.MODE_PRIVATE);
        String log=line+"\n"+p.getString("events","");
        String[] lines=log.split("\n");StringBuilder out=new StringBuilder();for(int i=0;i<Math.min(40,lines.length);i++)out.append(lines[i]).append('\n');
        p.edit().putString("events",out.toString()).apply();
    }
    static String read(Context c){return c.getSharedPreferences(PREF,Context.MODE_PRIVATE).getString("events","");}
    static void clear(Context c){c.getSharedPreferences(PREF,Context.MODE_PRIVATE).edit().clear().apply();}
}
