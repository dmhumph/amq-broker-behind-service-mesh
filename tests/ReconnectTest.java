// Opens N separate connections that reconnect through the client library and
// measures how long each one is unusable when a broker crashes. Used to see
// what happens to reconnect attempts in the first second after a crash, while
// the gateway still lists the crashed broker.
//
// Each connection sends itself a small non-persistent message four times a
// second and waits for it to come back. A connection is "usable" when that
// round trip works.
//
// Lines in /tmp/flight/<run>-watch-<label>.log:
//   <epoch ms> <connection> CONNECTED
//   <epoch ms> <connection> GAP <ms>     a round trip worked again after <ms> without one
//   <epoch ms> <connection> EVENT <name> what the client library reported
//
// The login is read from AMQ_USER / AMQ_PASSWORD and never printed.
import java.io.File;
import java.io.FileWriter;
import java.io.PrintWriter;
import javax.jms.Connection;
import javax.jms.ConnectionFactory;
import javax.jms.DeliveryMode;
import javax.jms.MessageConsumer;
import javax.jms.MessageProducer;
import javax.jms.Queue;
import javax.jms.Session;

public class ReconnectTest {
    static PrintWriter out;
    static volatile boolean running = true;

    static synchronized void log(String s) {
        out.println(System.currentTimeMillis() + " " + s);
        out.flush();
    }

    public static void main(String[] a) throws Exception {
        final String proto = a[0], url = a[1], label = a[3], run = a[4];
        int n = Integer.parseInt(a[2]);
        long end = System.currentTimeMillis() + Integer.parseInt(a[5]) * 1000L;
        out = new PrintWriter(new FileWriter("/tmp/flight/" + run + "-watch-" + label + ".log"));
        final String user = System.getenv("AMQ_USER"), pw = System.getenv("AMQ_PASSWORD");
        File stop = new File("/tmp/flight/" + run + ".stop");
        for (int i = 0; i < n; i++) {
            final int id = i;
            ConnectionFactory cf = proto.equals("amqp")
                    ? new org.apache.qpid.jms.JmsConnectionFactory(url)
                    : new org.apache.activemq.artemis.jms.client.ActiveMQConnectionFactory(url);
            final Connection c = cf.createConnection(user, pw);
            c.setExceptionListener(e -> log(id + " EVENT exception " + e.getClass().getSimpleName()));
            if (!proto.equals("amqp")) {
                ((org.apache.activemq.artemis.jms.client.ActiveMQConnection) c)
                        .setFailoverListener(ev -> log(id + " EVENT " + ev));
            }
            final Session s = c.createSession(false, Session.AUTO_ACKNOWLEDGE);
            Queue q = s.createQueue("rc." + run + "." + label + "." + i);
            final MessageConsumer mc = s.createConsumer(q);
            final MessageProducer mp = s.createProducer(q);
            mp.setDeliveryMode(DeliveryMode.NON_PERSISTENT);
            c.start();
            log(id + " CONNECTED");
            Thread t = new Thread(() -> {
                long lastOk = System.currentTimeMillis();
                while (running) {
                    try {
                        mp.send(s.createTextMessage("ping"));
                        if (mc.receive(1000) != null) {
                            long now = System.currentTimeMillis();
                            if (now - lastOk > 1500) log(id + " GAP " + (now - lastOk));
                            lastOk = now;
                        }
                        Thread.sleep(250);
                    } catch (Exception e) {
                        try { Thread.sleep(100); } catch (InterruptedException ignored) { }
                    }
                }
            });
            t.setDaemon(true);
            t.start();
        }
        while (System.currentTimeMillis() < end && !stop.exists()) Thread.sleep(500);
        running = false;
        log("-1 END");
        System.exit(0);
    }
}
