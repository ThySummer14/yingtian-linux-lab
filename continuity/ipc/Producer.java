package lab.yingtian.ipc;

import android.app.Service;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.ServiceConnection;
import android.os.Binder;
import android.os.IBinder;
import android.os.Looper;
import android.os.Parcel;
import android.os.ParcelFileDescriptor;
import android.os.Process;
import android.os.RemoteException;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import java.io.FileDescriptor;
import java.io.IOException;
import java.util.concurrent.Callable;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** One experiment per process. The guarded launcher force-stops this package between trials. */
public final class Producer extends Service {
    private static final String TOKEN = "lab.yingtian.ipc.Producer";
    private static final int START = IBinder.FIRST_CALL_TRANSACTION, FINISH = START + 1;
    private static native boolean startRender(int wire, int sync, boolean direct, int w, int h);
    private static native boolean finishRender();
    private static native boolean startDisplay(int wire, int sync, int w, int h);

    private final Binder endpoint = new Binder(TOKEN) {
        private boolean used, active;

        @Override protected synchronized boolean onTransact(int code, Parcel data, Parcel reply, int flags)
                throws RemoteException {
            if (code != START && code != FINISH) return super.onTransact(code, data, reply, flags);
            data.enforceInterface(TOKEN);
            int caller = Binder.getCallingPid();
            if (reply == null || caller <= 0 || caller == Process.myPid() ||
                    Binder.getCallingUid() != Process.myUid()) throw new SecurityException();
            boolean ok;
            if (code == START) {
                if (used) throw new IllegalStateException();
                used = true;
                try (ParcelFileDescriptor wire = data.readFileDescriptor();
                     ParcelFileDescriptor sync = data.readFileDescriptor()) {
                    boolean direct = data.readBoolean();
                    int w = data.readInt(), h = data.readInt();
                    data.enforceNoDataAvail();
                    if (wire == null || sync == null || w <= 0 || h <= 0) throw new IllegalArgumentException();
                    active = ok = startRender(wire.detachFd(), sync.detachFd(), direct, w, h);
                } catch (IOException e) {
                    throw new IllegalStateException();
                }
            } else {
                data.enforceNoDataAvail();
                if (!active) throw new IllegalStateException();
                active = false;
                ok = finishRender();
            }
            reply.writeNoException();
            reply.writeBoolean(ok);
            return true;
        }
    };

    @Override public IBinder onBind(Intent intent) {
        System.loadLibrary("flow");
        return endpoint;
    }

    // The Parcel owns a duplicate of the peer until recycled. The caller owns the local end.
    private static ParcelFileDescriptor pair(Parcel request) throws ErrnoException, IOException {
        FileDescriptor local = new FileDescriptor(), peer = new FileDescriptor();
        Os.socketpair(OsConstants.AF_UNIX, OsConstants.SOCK_SEQPACKET | OsConstants.SOCK_CLOEXEC,
                0, local, peer);
        try {
            request.writeFileDescriptor(peer);
            return ParcelFileDescriptor.dup(local);
        } finally {
            try { Os.close(peer); } finally { Os.close(local); }
        }
    }

    private static FutureTask<Boolean> launch(Callable<Boolean> work) {
        FutureTask<Boolean> task = new FutureTask<>(work);
        Thread thread = new Thread(task, "ipc-lab");
        thread.setDaemon(true);
        thread.start();
        return task;
    }

    public static final class Connection implements ServiceConnection, AutoCloseable {
        private final Context context;
        private final CompletableFuture<IBinder> bound = new CompletableFuture<>();
        private IBinder remote;
        private boolean registered;

        private Connection(Context context) { this.context = context; }

        @Override public void onServiceConnected(ComponentName name, IBinder service) {
            bound.complete(service);
        }
        @Override public void onServiceDisconnected(ComponentName name) {
            bound.completeExceptionally(new IllegalStateException());
        }
        @Override public void onBindingDied(ComponentName name) { onServiceDisconnected(name); }
        @Override public void onNullBinding(ComponentName name) { onServiceDisconnected(name); }

        private FutureTask<Boolean> call(int code, Parcel request) {
            return launch(() -> {
                Parcel reply = Parcel.obtain();
                try {
                    if (!remote.transact(code, request, reply, 0)) return false;
                    reply.readException();
                    boolean result = reply.readBoolean();
                    reply.enforceNoDataAvail();
                    return result;
                } finally {
                    reply.recycle();
                    request.recycle();
                }
            });
        }

        private boolean start(boolean direct, int w, int h) throws Exception {
            remote = bound.get(10, TimeUnit.SECONDS);
            if (remote instanceof Binder) return false;
            Parcel request = Parcel.obtain(remote);
            boolean submitted = false;
            try {
                request.writeInterfaceToken(TOKEN);
                try (ParcelFileDescriptor wire = pair(request); ParcelFileDescriptor sync = pair(request)) {
                    request.writeBoolean(direct);
                    request.writeInt(w);
                    request.writeInt(h);
                    // Neither endpoint must wait for its peer's handshake before starting.
                    long end = System.nanoTime() + TimeUnit.SECONDS.toNanos(30);
                    FutureTask<Boolean> render = call(START, request);
                    submitted = true;
                    int a = wire.detachFd(), b = sync.detachFd();
                    FutureTask<Boolean> display = launch(() -> startDisplay(a, b, w, h));
                    return render.get(30, TimeUnit.SECONDS) &&
                            display.get(end - System.nanoTime(), TimeUnit.NANOSECONDS);
                }
            } finally {
                if (!submitted) request.recycle();
            }
        }

        public boolean finish() throws Exception {
            if (!registered || remote == null) return false;
            Parcel request = Parcel.obtain(remote);
            request.writeInterfaceToken(TOKEN);
            return call(FINISH, request).get(30, TimeUnit.SECONDS);
        }

        @Override public void close() {
            if (registered) {
                registered = false;
                context.unbindService(this);
            }
        }
    }

    public static Connection connect(Context context, boolean direct, int w, int h) throws Exception {
        if (Looper.myLooper() == Looper.getMainLooper()) throw new IllegalStateException();
        Connection c = new Connection(context);
        boolean ready = false;
        try {
            c.registered = context.bindService(new Intent(context, Producer.class), c, Context.BIND_AUTO_CREATE);
            if (!c.registered || !c.start(direct, w, h)) throw new IllegalStateException();
            ready = true;
            return c;
        } finally {
            if (!ready) c.close();
        }
    }
}
