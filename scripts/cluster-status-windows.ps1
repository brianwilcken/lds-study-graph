# Query interactive sessions directly so this also works on Windows Home.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Runtime.InteropServices;

public static class ClusterSessions {
    [StructLayout(LayoutKind.Sequential)]
    private struct Session {
        public int Id;
        public IntPtr Station;
        public int State;
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct Details {
        public int Id, State, Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 33)] public string Station;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 21)] public string User;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 18)] public string Domain;
        public long Logon, Connect, Disconnect, LastInput, Current;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ExtendedInfo {
        public int Level;
        public Details Data;
    }

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSEnumerateSessionsW(IntPtr server, int reserved, int version,
        out IntPtr buffer, out int count);

    [DllImport("wtsapi32.dll", SetLastError = true)]
    private static extern bool WTSQuerySessionInformationW(IntPtr server, int id, int infoClass,
        out IntPtr buffer, out int size);

    [DllImport("wtsapi32.dll")]
    private static extern void WTSFreeMemory(IntPtr buffer);

    public static string[] Read() {
        const int Active = 0, Disconnected = 4, SessionInfoEx = 25;
        IntPtr buffer;
        int count;
        var result = new List<string>();
        if (!WTSEnumerateSessionsW(IntPtr.Zero, 0, 1, out buffer, out count))
            throw new Win32Exception(Marshal.GetLastWin32Error());
        try {
            int stride = Marshal.SizeOf(typeof(Session));
            for (int i = 0; i < count; i++) {
                var session = (Session)Marshal.PtrToStructure(IntPtr.Add(buffer, i * stride), typeof(Session));
                if (session.Id == 0 || (session.State != Active && session.State != Disconnected)) continue;
                IntPtr info;
                int size;
                if (!WTSQuerySessionInformationW(IntPtr.Zero, session.Id, SessionInfoEx, out info, out size)) {
                    result.Add("Session details unavailable");
                    continue;
                }
                try {
                    if (size < Marshal.SizeOf(typeof(ExtendedInfo))) continue;
                    var details = (ExtendedInfo)Marshal.PtrToStructure(info, typeof(ExtendedInfo));
                    if (details.Level != 1 || String.IsNullOrEmpty(details.Data.User)) continue;
                    if (session.State == Disconnected) result.Add("Disconnected");
                    else if (details.Data.Flags == 0) result.Add("Locked");
                    else if (details.Data.LastInput > 0 && details.Data.Current >= details.Data.LastInput) {
                        long idleMinutes = (details.Data.Current - details.Data.LastInput) / TimeSpan.TicksPerMinute;
                        result.Add(String.Format("Connected ({0}m idle)", idleMinutes));
                    } else result.Add("Connected (idle unknown)");
                } finally { WTSFreeMemory(info); }
            }
        } finally { WTSFreeMemory(buffer); }
        return result.ToArray();
    }
}
'@

[pscustomobject]@{sessions = @([ClusterSessions]::Read())} | ConvertTo-Json -Compress
