package com.termux.app.mca;

import android.content.Context;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.concurrent.TimeUnit;
import org.json.JSONObject;

/** Existing private Python helper, reused by UI and proof service. Serialized across callers. */
final class McaGatewayClient {
    static JSONObject error(String s){JSONObject j=new JSONObject();try{j.put("ok",false).put("error",s);}catch(Exception ignored){}return j;}
    static synchronized JSONObject execute(Context c,JSONObject input)throws Exception{
        if(Thread.currentThread().isInterrupted())return error("CANCELLED");
        McaSettings settings=new McaSettings(c);
        if(!"local".equals(input.optString("mode"))&&!"local_commands".equals(input.optString("mode"))&&!settings.eligible(c))return error("NETWORK_POLICY_WAIT");
        input.put("timeout",settings.number("timeout"));
        File files=c.getFilesDir(),home=new File(files,"home"),prefix=new File(files,"usr"),dir=new File(files,"mca-pairing");
        File python=new File(prefix,"bin/python");
        if(!python.isFile())return error("PYTHON_REQUIRED");
        if(!dir.isDirectory()&&!dir.mkdirs())throw new IOException();
        for(String name:new String[]{"gateway_pair.py","gateway_pair_worker.mjs","gateway_recovery_worker.mjs","cloud_tools.py","android_tools.json","mca.py","mca_full.py"}){
            File dest=new File(dir,name);ByteArrayOutputStream bytes=new ByteArrayOutputStream();
            try(InputStream in=c.getAssets().open("mca/"+name)){
                byte[] b=new byte[8192];int n;while((n=in.read(b))!=-1)bytes.write(b,0,n);
            }
            byte[] expected=bytes.toByteArray();
            // Long-running listener checks bundled bytes, without rewriting unchanged files every poll.
            if(java.nio.file.Files.isRegularFile(dest.toPath(),java.nio.file.LinkOption.NOFOLLOW_LINKS)&&dest.length()==expected.length&&
               java.util.Arrays.equals(java.nio.file.Files.readAllBytes(dest.toPath()),expected))continue;
            File temp=File.createTempFile("pair-",".tmp",dir);
            try(OutputStream out=new FileOutputStream(temp)){out.write(expected);}
            if(!temp.renameTo(dest)){temp.delete();throw new IOException();}
        }
        ProcessBuilder pb=new ProcessBuilder(python.getPath(),"-I",new File(dir,"gateway_pair.py").getPath()).directory(home);
        pb.redirectError(new File("/dev/null"));
        Map<String,String> env=pb.environment();
        env.put("HOME",home.getPath());env.put("PREFIX",prefix.getPath());env.put("PATH",new File(prefix,"bin").getPath()+":/system/bin");env.put("TMPDIR",new File(prefix,"tmp").getPath());
        env.remove("MCA_STATE_DIR");env.remove("PYTHONHOME");env.remove("PYTHONPATH");env.remove("PYTHONSTARTUP");
        File preload=new File(prefix,"lib/libtermux-exec.so");if(preload.isFile())env.put("LD_PRELOAD",preload.getPath());
        java.lang.Process proc=pb.start();
        try{
            try(OutputStream out=proc.getOutputStream()){out.write((input.toString()+"\n").getBytes(StandardCharsets.UTF_8));}
            finally{input.remove("token");input.remove("profile");input.remove("account");}
            String mode=input.optString("mode");
            long waitSeconds="recover".equals(mode)?360:("install".equals(mode)||"rotate_secret".equals(mode))?240:100;
            if(!proc.waitFor(waitSeconds,TimeUnit.SECONDS)){proc.destroyForcibly();throw new IOException();}
            byte[] b=new byte[4096];int n;ByteArrayOutputStream bytes=new ByteArrayOutputStream();
            try(InputStream in=proc.getInputStream()){while((n=in.read(b))!=-1){if(bytes.size()+n>16384)throw new IOException();bytes.write(b,0,n);}}
            if(proc.exitValue()!=0)throw new IOException();
            return new JSONObject(new String(bytes.toByteArray(),StandardCharsets.UTF_8));
        }finally{proc.destroy();}
    }
}
