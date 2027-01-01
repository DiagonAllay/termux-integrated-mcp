package com.termux.app.mca;
import android.content.*;
/** Only the owner-opted-in harmless probe listener may start after ordinary unlocked boot. */
public final class McaBootReceiver extends BroadcastReceiver {
    @Override public void onReceive(Context c,Intent i){
        if(Intent.ACTION_BOOT_COMPLETED.equals(i.getAction())&&new McaSettings(c).bool("boot"))McaProofService.start(c);
    }
}
