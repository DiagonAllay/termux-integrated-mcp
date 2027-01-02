package com.termux.app.mca;

import java.util.function.Predicate;

/** Local-only selection. Matching an app always requires the existing eligibility filter. */
final class McaAppScope {
    static final String ALL_APPS="@all-supported";
    static boolean all(String scope){return ALL_APPS.equals(scope);}
    static boolean valid(String scope,Predicate<String> eligible){
        return all(scope)||(scope!=null&&!scope.isEmpty()&&eligible.test(scope));
    }
    static boolean permits(String scope,String pkg,Predicate<String> eligible){
        return scope!=null&&!scope.isEmpty()&&pkg!=null&&!pkg.isEmpty()&&
            (all(scope)||scope.equals(pkg))&&eligible.test(pkg);
    }
    static boolean sameTarget(String expectedPackage,String actualPackage,String expectedDigest,String actualDigest){
        return expectedPackage!=null&&!expectedPackage.isEmpty()&&expectedPackage.equals(actualPackage)&&
            expectedDigest!=null&&!expectedDigest.isEmpty()&&expectedDigest.equals(actualDigest);
    }
}
