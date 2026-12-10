// Numbered messages through the gateway while a broker is crashed.
//
//   produce: sends persistent messages numbered 0,1,2,... at a steady rate.
//            Each send waits for the broker's confirmation. A send that fails
//            is repeated with the same number until it is confirmed, which is
//            what an application that must not lose messages does.
//   consume: receives with AUTO_ACKNOWLEDGE and logs every number it gets.
//
// Reconnect style:
//   app: on any error, throw the connection away and open a new one.
//   lib: keep the connection and let the client library reconnect
//        (core: reconnectAttempts on the URL, AMQP: a failover: URL).
//
// Every event is one line in /tmp/flight/<run>-<mode>.log:
//   <epoch ms> C                 connected
//   <epoch ms> S <n> <ms> <try>  send confirmed (how long it took, which try)
//   <epoch ms> F <n> <error>     send or receive failed
//   <epoch ms> R <n> <redelivered 0/1> <delivery count>
//   <epoch ms> X <error>         the library reported a connection error
// tests/flight_report.py turns the two logs into the counts.
//
// The login is read from AMQ_USER / AMQ_PASSWORD and never printed.
import java.io.File;
import java.io.FileWriter;
import java.io.PrintWriter;
import javax.jms.Connection;
import javax.jms.ConnectionFactory;
import javax.jms.DeliveryMode;
import javax.jms.Message;
import javax.jms.MessageConsumer;
import javax.jms.MessageProducer;
import javax.jms.Session;
import javax.jms.TextMessage;

public class FlightTest {
    static final String DIR = "/tmp/flight";
    static PrintWriter out;

    static synchronized void log(String s) {
        out.println(System.currentTimeMillis() + " " + s);
        out.flush();
    }

    static String why(Throwable e) {
        String m = e.getClass().getSimpleName() + ": " + String.valueOf(e.getMessage());
        m = m.replace('\n', ' ').replace('\r', ' ');
        return m.substring(0, Math.min(140, m.length()));
    }

    static ConnectionFactory factory(String proto, String url) throws Exception {
        if (proto.equals("amqp")) {
            return new org.apache.qpid.jms.JmsConnectionFactory(url);
        }
        return new org.apache.activemq.artemis.jms.client.ActiveMQConnectionFactory(url);
    }

    static void closeLater(final Connection c) {
        if (c == null) return;
        Thread t = new Thread(() -> { try { c.close(); } catch (Exception ignored) { } });
        t.setDaemon(true);   // closing a dead connection can block; never wait for it
        t.start();
    }

    public static void main(String[] a) throws Exception {
        String mode = a[0], proto = a[1], url = a[2], queue = a[3], run = a[4];
        int seconds = Integer.parseInt(a[5]);
        int rate = Integer.parseInt(a[6]);
        boolean lib = a[7].equals("lib");
        out = new PrintWriter(new FileWriter(DIR + "/" + run + "-" + mode + ".log"));
        ConnectionFactory cf = factory(proto, url);
        String user = System.getenv("AMQ_USER"), pw = System.getenv("AMQ_PASSWORD");
        File go = new File(DIR + "/" + run + ".go"), stop = new File(DIR + "/" + run + ".stop");

        Connection c = null;
        Session s = null;
        MessageProducer p = null;
        MessageConsumer mc = null;
        boolean produce = mode.equals("produce");
        String body = "x".repeat(200);
        int n = 0, tries = 0, failsInARow = 0;
        long end = Long.MAX_VALUE, interval = 1000L / Math.max(1, rate);
        boolean started = !produce;

        while (System.currentTimeMillis() < end && !stop.exists()) {
            long t0 = System.currentTimeMillis();
            try {
                if (c == null) {
                    c = cf.createConnection(user, pw);
                    c.setExceptionListener(e -> log("X " + why(e)));
                    s = c.createSession(false, Session.AUTO_ACKNOWLEDGE);
                    if (produce) {
                        p = s.createProducer(s.createQueue(queue));
                        p.setDeliveryMode(DeliveryMode.PERSISTENT);
                        // a consumer on a marker queue, only so the broker this
                        // connection landed on can be seen from the broker side
                        s.createConsumer(s.createQueue("wh." + run));
                    } else {
                        mc = s.createConsumer(s.createQueue(queue));
                    }
                    c.start();
                    log("C");
                    failsInARow = 0;
                }
                if (!started) {            // producer: wait for the go signal once
                    while (!go.exists()) Thread.sleep(200);
                    started = true;
                    end = System.currentTimeMillis() + seconds * 1000L;
                    t0 = System.currentTimeMillis();
                }
                if (produce) {
                    TextMessage m = s.createTextMessage(body);
                    m.setIntProperty("n", n);
                    tries++;
                    p.send(m);
                    log("S " + n + " " + (System.currentTimeMillis() - t0) + " " + tries);
                    n++;
                    tries = 0;
                    failsInARow = 0;
                    long left = interval - (System.currentTimeMillis() - t0);
                    if (left > 0) Thread.sleep(left);
                } else {
                    Message m = mc.receive(1000);
                    if (m != null) {
                        int count = 0;
                        try { count = m.getIntProperty("JMSXDeliveryCount"); } catch (Exception ignored) { }
                        log("R " + m.getIntProperty("n") + " " + (m.getJMSRedelivered() ? 1 : 0) + " " + count);
                    }
                    failsInARow = 0;
                }
            } catch (Exception e) {
                log("F " + (produce ? n : -1) + " " + why(e));
                failsInARow++;
                // app style: always start over. lib style: keep the connection
                // unless the library has clearly given up on it.
                if (!lib || c == null || failsInARow >= 20) {
                    closeLater(c);
                    c = null;
                    failsInARow = 0;
                }
                Thread.sleep(250);
            }
        }
        log("E " + n);
        closeLater(c);
        Thread.sleep(500);
        System.exit(0);
    }
}
