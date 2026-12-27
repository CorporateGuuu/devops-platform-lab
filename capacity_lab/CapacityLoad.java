import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URI;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicLong;

/** Bounded synthetic GET workload; only the disposable lab Service is targeted. */
public class CapacityLoad {
    private static final URI TARGET = URI.create("http://capacity-catalog/api/products");

    private static void worker(long deadline, AtomicLong ok, AtomicLong errors) {
        while (System.nanoTime() < deadline && !Thread.currentThread().isInterrupted()) {
            HttpURLConnection connection = null;
            try {
                connection = (HttpURLConnection) TARGET.toURL().openConnection();
                connection.setInstanceFollowRedirects(false);
                connection.setConnectTimeout(2000);
                connection.setReadTimeout(2000);
                connection.setRequestProperty("Connection", "close");
                int status = connection.getResponseCode();
                if (status == 200) {
                    try (InputStream stream = connection.getInputStream()) {
                        byte[] bytes = stream.readNBytes(65537);
                        String body = new String(bytes, StandardCharsets.UTF_8);
                        if (bytes.length <= 65536 && body.contains("\"type\":\"imagery\"")
                                && body.contains("\"type\":\"report\"") && body.contains("\"type\":\"map\"")) {
                            ok.incrementAndGet();
                        } else errors.incrementAndGet();
                    }
                } else {
                    errors.incrementAndGet();
                }
            } catch (Exception ex) {
                errors.incrementAndGet();
            } finally {
                if (connection != null) connection.disconnect();
            }
            try {
                Thread.sleep(5);
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
            }
        }
    }

    public static void main(String[] args) throws Exception {
        int workers = Integer.parseInt(args[0]);
        int seconds = Integer.parseInt(args[1]);
        if (workers < 1 || workers > 24 || seconds < 5 || seconds > 180) {
            throw new IllegalArgumentException("out of lab bounds");
        }
        AtomicLong ok = new AtomicLong(), errors = new AtomicLong();
        long start = System.nanoTime();
        long deadline = start + TimeUnit.SECONDS.toNanos(seconds);
        var pool = Executors.newFixedThreadPool(workers);
        for (int i = 0; i < workers; i++) {
            pool.submit(() -> worker(deadline, ok, errors));
        }
        pool.shutdown();
        if (!pool.awaitTermination(seconds + 10L, TimeUnit.SECONDS)) {
            pool.shutdownNow();
            throw new IllegalStateException("load worker timeout");
        }
        System.out.printf("{\"successes\":%d,\"errors\":%d,\"durationSeconds\":%.3f}%n",
                ok.get(), errors.get(), (System.nanoTime() - start) / 1e9);
        if (ok.get() < 100 || errors.get() > Math.max(1, ok.get() / 100)) System.exit(1);
    }
}
