package edu.northeastern.cs5010.desktop.client;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

import java.io.IOException;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.time.Instant;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.catchThrowableOfType;

class BackendClientTest {
    private HttpServer server;
    private BackendClient client;
    private final AtomicReference<String> lastBody = new AtomicReference<>();
    private final AtomicReference<String> lastContentType = new AtomicReference<>();

    @Test
    void capabilitiesSupplyProductDefaultsAndSupportedRanges() {
        respond("/api/v1/capabilities", 200, """
                {"forecastHorizonsMinutes":[15,30,60],"forecastMinimumHistoryMinutes":60,
                 "forecastSensorIds":["S1"],"productCategories":[{"code":"FRESH_POULTRY_AEROBIC",
                 "label":"Fresh poultry (aerobic storage)","initialLogCount":{"min":1,"max":4,"defaultValue":2},
                 "physiologicalStateAlpha0":{"min":0.1,"max":1,"defaultValue":1},
                 "validatedTemperatureRangeC":{"min":0,"max":30,"defaultValue":4}}],
                 "maxUploadBytes":1000,"shelfLifeMaxGapMinutes":10}
                """);
        var capabilities = client.capabilities();
        assertThat(capabilities.productCategories()).singleElement().satisfies(category -> {
            assertThat(category.code()).isEqualTo("FRESH_POULTRY_AEROBIC");
            assertThat(category.initialLogCount().defaultValue()).isEqualTo(2);
            assertThat(category.physiologicalStateAlpha0().min()).isEqualTo(0.1);
            assertThat(category.validatedTemperatureRangeC().max()).isEqualTo(30);
        });
        assertThat(capabilities.shelfLifeMaxGapMinutes()).isEqualTo(10);
    }

    @Test
    void productCrudPreservesSourceAndOptimisticVersion() throws IOException {
        String product = """
                {"id":"p1","name":"Batch","category":"FRESH_POULTRY_AEROBIC","initialLogCount":2,
                 "physiologicalStateAlpha0":1,"temperatureSource":{"datasetId":"d1","sensorId":"S1",
                 "start":"2024-09-02T09:36:00","end":"2024-09-02T11:36:00"},
                 "notes":"demo","status":"ACTIVE","version":3,
                 "createdAt":"2026-11-07T20:00:00Z","updatedAt":"2026-11-07T20:00:00Z"}
                """;
        AtomicReference<String> method = new AtomicReference<>();
        server.createContext("/api/v1/products", exchange -> {
            method.set(exchange.getRequestMethod());
            lastBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            boolean list = "GET".equals(method.get());
            send(exchange, "DELETE".equals(method.get()) ? 204 : list ? 200 : 201,
                    "DELETE".equals(method.get()) ? "" : list ? "[" + product + "]" : product);
        });
        var source = new ApiModels.TemperatureSource("d1", "S1", "2024-09-02T09:36:00", "2024-09-02T11:36:00");
        var created = client.createProduct(new ApiModels.ProductRequest("Batch", "FRESH_POULTRY_AEROBIC",
                2.0, 1.0, source, "demo", null));
        assertThat(method.get()).isEqualTo("POST");
        assertThat(created.temperatureSource()).isEqualTo(source);
        JsonNode sent = new ObjectMapper().readTree(lastBody.get());
        assertThat(sent.get("version").isNull()).isTrue();
        client.updateProduct("p1", new ApiModels.ProductRequest("Batch", "FRESH_POULTRY_AEROBIC",
                2.0, 1.0, source, "demo", created.version()));
        assertThat(method.get()).isEqualTo("PUT");
        assertThat(new ObjectMapper().readTree(lastBody.get()).get("version").asLong()).isEqualTo(3);
        assertThat(client.products()).singleElement().satisfies(p -> assertThat(p.id()).isEqualTo("p1"));
        client.deleteProduct("p1");
        assertThat(method.get()).isEqualTo("DELETE");
    }

    @Test
    void shelfLifePostsOnlyProductAndFutureAssumptionAndReopensSavedResponse() throws IOException {
        String response = """
                {"id":"s1","type":"SHELF_LIFE","createdAt":"2026-11-07T20:00:00Z","productId":"p1",
                 "productName":"Batch","category":"FRESH_POULTRY_AEROBIC",
                 "temperatureSource":{"datasetId":"d1","sensorId":"S1","start":"2024-09-02T09:36:00",
                 "end":"2024-09-02T11:36:00"},"futureTemperatureC":4,"remainingShelfLifeHours":60,
                 "shelfLifeUsedFraction":0.2,"spoilageRisk":"LOW","estimatedLogCount":2.5,"pastSpoilageLevel":false,
                 "factors":{"minutesAbove4C":12,"peakTemperatureC":6,"meanTemperatureC":4,
                 "growthShareAbove4C":0.3},"interpolatedMinutes":2,"flags":["INTERPOLATED"],
                 "limitations":["Not a safety guarantee"],"model":{"name":"poultry","version":"v1",
                 "citationDoi":"10.example/model","mlServiceVersion":"0.1"},"durationMs":15}
                """;
        respond("/api/v1/predictions/shelf-life", 201, response);
        respond("/api/v1/predictions/s1", 200, response);
        var result = client.shelfLife(new ApiModels.ShelfLifeRequest("p1", null));
        JsonNode sent = new ObjectMapper().readTree(lastBody.get());
        assertThat(sent.size()).isEqualTo(2);
        assertThat(sent.get("productId").asText()).isEqualTo("p1");
        assertThat(sent.get("futureTemperatureC").isNull()).isTrue();
        assertThat(result.factors().growthShareAbove4C()).isEqualTo(0.3);
        assertThat(result.model().citationDoi()).isEqualTo("10.example/model");
        assertThat(client.savedShelfLife("s1")).isEqualTo(result);
        client.shelfLife(new ApiModels.ShelfLifeRequest("p1", 5.0));
        assertThat(new ObjectMapper().readTree(lastBody.get()).get("futureTemperatureC").asDouble()).isEqualTo(5);
    }

    @Test
    void productVersionConflictIsNotHidden() {
        respond("/api/v1/products/p1", 409, """
                {"status":409,"code":"VERSION_CONFLICT","title":"Product changed",
                 "detail":"Reload the product before editing again.","errors":[]}""");
        var error = catchThrowableOfType(BackendException.class, () -> client.updateProduct("p1",
                new ApiModels.ProductRequest("Batch", "FRESH_POULTRY_AEROBIC", 2.0, 1.0, null, "", 1L)));
        assertThat(error.error().code()).isEqualTo("VERSION_CONFLICT");
    }

    @BeforeEach
    void start() throws IOException {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.start();
        client = new BackendClient("http://127.0.0.1:" + server.getAddress().getPort() + "/");
    }

    @AfterEach
    void stop() {
        server.stop(0);
    }

    private void respond(String path, int status, String body) {
        server.createContext(path, exchange -> {
            lastBody.set(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
            lastContentType.set(exchange.getRequestHeaders().getFirst("Content-Type"));
            send(exchange, status, body);
        });
    }

    private static void send(HttpExchange exchange, int status, String body) throws IOException {
        byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
        exchange.getResponseHeaders().add("Content-Type", "application/json");
        exchange.sendResponseHeaders(status, bytes.length == 0 ? -1 : bytes.length);
        if (bytes.length > 0) {
            exchange.getResponseBody().write(bytes);
        }
        exchange.close();
    }

    @Test
    void readsStatusAndIgnoresUnknownFields() {
        respond("/api/v1/status", 200, """
                {"backend":"UP","database":"DOWN","mlService":"NOT_READY","mlDetail":"models missing",
                 "checkedAt":"2026-11-07T20:00:00Z","somethingNew":1}""");

        ApiModels.Status status = client.status();

        assertThat(status.database()).isEqualTo("DOWN");
        assertThat(status.mlService()).isEqualTo("NOT_READY");
        assertThat(status.checkedAt()).hasToString("2026-11-07T20:00:00Z");
    }

    @Test
    void readsPagedAuditEntriesFromTheBackendWithFilters() {
        AtomicReference<String> query = new AtomicReference<>();
        server.createContext("/api/v1/audit-logs", exchange -> {
            query.set(exchange.getRequestURI().getQuery());
            send(exchange, 200, """
                    {"items":[{"id":"a-1","timestamp":"2026-11-07T20:00:00Z","category":"ML",
                               "eventType":"ML_INFERENCE_FAILED","outcome":"FAILURE","source":"ml.predict_temperature",
                               "actor":"service:ml","host":"local",
                               "details":{},"error":{"code":"HTTP_422","message":"Invalid input"}}],
                     "page":1,"size":50,"total":51,"eventTypes":["ML_INFERENCE_FAILED"]}
                    """);
        });

        var result = client.auditLogs("ML", "ML_INFERENCE_FAILED", "FAILURE",
                Instant.parse("2026-11-07T20:00:00Z"), null, 1);

        assertThat(query.get()).isEqualTo(
                "page=1&category=ML&eventType=ML_INFERENCE_FAILED&outcome=FAILURE&from=2026-11-07T20:00:00Z");
        assertThat(result.total()).isEqualTo(51);
        assertThat(result.items()).singleElement().satisfies(entry -> {
            assertThat(entry.timestamp()).isEqualTo(Instant.parse("2026-11-07T20:00:00Z"));
            assertThat(entry.error().code()).isEqualTo("HTTP_422");
        });
    }

    @Test
    void errorBodyBecomesBackendExceptionWithUserMessage() {
        respond("/api/v1/datasets", 422, """
                {"status":422,"code":"CSV_INVALID","title":"The CSV file could not be used",
                 "detail":"Missing required column 'Temperature'.",
                 "errors":[{"field":"file","row":1,"message":"Missing required column 'Temperature'"}],
                 "auditId":"a-1"}""");

        BackendException e = catchThrowableOfType(BackendException.class, () -> client.datasets());

        assertThat(e.getMessage()).isEqualTo("Missing required column 'Temperature'.");
        assertThat(e.error().code()).isEqualTo("CSV_INVALID");
        assertThat(e.error().errors()).hasSize(1);
        assertThat(e.error().auditId()).isEqualTo("a-1");
    }

    @Test
    void errorWithoutOurFormatStillHasAMessage() {
        respond("/api/v1/datasets", 500, "<html>oops</html>");

        BackendException e = catchThrowableOfType(BackendException.class, () -> client.datasets());

        assertThat(e.error().code()).isEqualTo("HTTP_500");
        assertThat(e.getMessage()).isEqualTo("The backend answered HTTP 500.");
    }

    @Test
    void stoppedBackendIsUnavailable() throws IOException {
        int port;
        try (ServerSocket socket = new ServerSocket(0)) {
            port = socket.getLocalPort();
        }

        BackendUnavailableException e = catchThrowableOfType(BackendUnavailableException.class,
                () -> new BackendClient("http://127.0.0.1:" + port).status());

        assertThat(e.getMessage()).isEqualTo("Cannot connect to the backend at http://127.0.0.1:" + port + ".");
    }

    @Test
    void uploadSendsMultipartWithFileAndOptionalFields(@TempDir Path dir) throws IOException {
        Path csv = dir.resolve("SENSOR02.csv");
        Files.writeString(csv, "Date;Time;Temperature\n02.09.2024;09:35:25;7.5\n");
        respond("/api/v1/datasets", 201, """
                {"id":"d-1","displayName":"Room","status":"READY","sensorIds":["SENSOR02"],"recordCount":1,
                 "acceptedRecordCount":1,"timeRange":{"start":"2024-09-02T09:35:25","end":"2024-09-02T09:35:25"}}""");

        ApiModels.Dataset stored = client.upload(csv, "Room", " ");

        assertThat(stored.id()).isEqualTo("d-1");
        assertThat(lastContentType.get()).startsWith("multipart/form-data; boundary=");
        String body = lastBody.get();
        assertThat(body).contains("name=\"file\"; filename=\"SENSOR02.csv\"")
                .contains("Date;Time;Temperature\n02.09.2024;09:35:25;7.5\n")
                .contains("name=\"displayName\"\r\n\r\nRoom\r\n")
                .doesNotContain("name=\"sensorId\"");
    }

    @Test
    void forecastPostsJsonAndReadsTheResult() {
        respond("/api/v1/predictions/temperature", 201, """
                {"id":"p-1","createdAt":"2026-11-07T20:01:09.412Z","datasetId":"d-1","sensorId":"SENSOR02",
                 "originTimestamp":"2024-09-09T14:00:00","currentTemperatureC":8.1,"thresholdC":10.0,
                 "currentlyAboveThreshold":false,
                 "forecasts":[{"horizonMinutes":15,"targetTimestamp":"2024-09-09T14:15:00",
                   "predictedTemperatureC":8.4,"predictedPeakTemperatureC":9.1,"predictedThresholdCrossing":false}],
                 "predictedMinTemperatureC":8.4,"predictedMaxTemperatureC":8.4,
                 "warning":{"level":"NONE","message":"No threshold crossing is forecast in the selected horizons."},
                 "observedAfterOrigin":[{"timestamp":"2024-09-09T14:15:00","temperatureC":null}],
                 "limitations":["a","b"],"model":{"name":"m","version":"v"},"durationMs":40}""");

        ApiModels.ForecastResult result = client.forecast(new ApiModels.ForecastRequest("d-1", "SENSOR02", null,
                List.of(15), 10.0));

        assertThat(lastContentType.get()).isEqualTo("application/json");
        assertThat(lastBody.get()).contains("\"datasetId\":\"d-1\"").contains("\"horizonsMinutes\":[15]")
                .contains("\"thresholdC\":10.0");
        assertThat(result.forecasts()).hasSize(1);
        assertThat(result.warning().level()).isEqualTo("NONE");
        assertThat(result.observedAfterOrigin().get(0).temperatureC()).isNull();
    }
}
