package edu.northeastern.cs5010.desktop.ui;

import edu.northeastern.cs5010.desktop.client.ApiModels;
import edu.northeastern.cs5010.desktop.client.BackendClient;
import javafx.application.Platform;
import javafx.scene.Node;
import javafx.scene.Scene;
import javafx.scene.control.Button;
import javafx.scene.control.CheckBox;
import javafx.scene.control.ComboBox;
import javafx.scene.control.Label;
import javafx.scene.control.TableView;
import javafx.scene.control.TextField;
import javafx.scene.control.TitledPane;
import javafx.scene.layout.VBox;
import javafx.stage.Window;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfSystemProperty;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

import static org.assertj.core.api.Assertions.assertThat;

/** Opt-in because JavaFX needs a graphical session, which is not available on headless CI. */
@EnabledIfSystemProperty(named = "desktop.guiTests", matches = "true")
class ShelfLifeViewTest {
    @BeforeAll
    static void startToolkit() throws Exception {
        CountDownLatch started = new CountDownLatch(1);
        Platform.startup(() -> {
            Platform.setImplicitExit(false);
            started.countDown();
        });
        assertThat(started.await(10, TimeUnit.SECONDS)).isTrue();
    }

    @AfterAll
    static void stopToolkit() throws Exception {
        fx(() -> {
            new ArrayList<>(Window.getWindows()).forEach(Window::hide);
            return null;
        });
        Platform.exit();
    }

    @Test
    void savesLinkedProductBlocksUnsavedEstimatesAndReopensHistory() throws Exception {
        FakeClient client = new FakeClient();
        Node root = fx(() -> {
            Node view = new ShelfLifeView(client).node();
            new Scene(new VBox(view), 900, 650);
            view.applyCss();
            return view;
        });
        await(() -> !combo(root, "product-dataset").getItems().isEmpty());
        fx(() -> {
            TitledPane advanced = (TitledPane) root.lookup("#advanced-microbiology");
            assertThat(advanced.isExpanded()).isFalse();
            assertThat(button(root, "initial-count-info").getTooltip().getText())
                    .contains("colony-forming units", "not a measurement");
            assertThat(button(root, "physiological-state-alpha0-info").getTooltip().getText())
                    .contains("adaptation", "no initial growth lag");
            ((TextField) root.lookup("#product-name")).setText("Batch");
            ((CheckBox) root.lookup("#link-history")).fire();
            combo(root, "product-dataset").getSelectionModel().selectFirst();
            assertThat(button(root, "save-product").isDisabled()).isFalse();
            assertThat(button(root, "estimate-shelf-life").isDisabled()).isTrue();
            button(root, "save-product").fire();
            assertThat(button(root, "save-product").isDisabled()).isTrue();
            return null;
        });
        await(() -> !button(root, "estimate-shelf-life").isDisabled());
        fx(() -> {
            assertThat(client.saved.temperatureSource().start()).isEqualTo("2024-09-02T09:36:00");
            assertThat(client.saved.version()).isNull();
            assertThat(client.saved.initialLogCount()).isEqualTo(2.0);
            assertThat(client.saved.physiologicalStateAlpha0()).isEqualTo(1.0);
            button(root, "estimate-shelf-life").fire();
            return null;
        });
        await(() -> !((VBox) root.lookup("#shelf-life-result")).getChildren().isEmpty());
        fx(() -> {
            assertThat(client.inference.futureTemperatureC()).isNull();
            assertThat(labels(root)).anyMatch(text -> text.contains("Remaining shelf life: 60.00 hours"));
            assertThat(labels(root)).contains("Not a safety guarantee");
            ((TextField) root.lookup("#product-name")).setText("Edited batch");
            TitledPane advanced = (TitledPane) root.lookup("#advanced-microbiology");
            advanced.setExpanded(true);
            ((TextField) root.lookup("#initial-count")).setText("3.0");
            ((TextField) root.lookup("#physiological-state-alpha0")).setText("0.5");
            advanced.setExpanded(false);
            assertThat(((VBox) root.lookup("#shelf-life-result")).getChildren()).isEmpty();
            assertThat(button(root, "estimate-shelf-life").isDisabled()).isTrue();
            button(root, "save-product").fire();
            return null;
        });
        await(() -> !button(root, "estimate-shelf-life").isDisabled());
        fx(() -> {
            assertThat(client.saved.version()).isEqualTo(1L);
            assertThat(client.saved.initialLogCount()).isEqualTo(3.0);
            assertThat(client.saved.physiologicalStateAlpha0()).isEqualTo(0.5);
            TextField future = (TextField) root.lookup("#future-temperature");
            future.setText("NaN");
            assertThat(button(root, "estimate-shelf-life").isDisabled()).isTrue();
            future.setText("6");
            button(root, "estimate-shelf-life").fire();
            return null;
        });
        await(() -> !((VBox) root.lookup("#shelf-life-result")).getChildren().isEmpty());
        assertThat(client.inference.futureTemperatureC()).isEqualTo(6);

        Node history = fx(() -> {
            Node view = new PredictionHistoryView(client).node();
            new Scene(new VBox(view));
            view.applyCss();
            return view;
        });
        await(() -> !history.lookup("#prediction-history").isDisabled());
        fx(() -> {
            combo(history, "prediction-type").getSelectionModel().select(2);
            history.lookupAll(".button").stream().filter(n -> n instanceof Button b && b.getText().equals("Apply"))
                    .map(Button.class::cast).findFirst().orElseThrow().fire();
            return null;
        });
        await(() -> !history.lookup("#prediction-history").isDisabled());
        fx(() -> {
            assertThat(client.historyType).isEqualTo("SHELF_LIFE");
            ((TableView<?>) history.lookup("#prediction-history")).getSelectionModel().selectFirst();
            button(history, "open-prediction").fire();
            return null;
        });
        await(() -> !history.lookup("#prediction-history").isDisabled());
        fx(() -> {
            assertThat(client.opened).isEqualTo("s1");
            assertThat(Window.getWindows()).anyMatch(w -> w.isShowing()
                    && labels(w.getScene().getRoot()).contains("Not a safety guarantee"));
            return null;
        });
    }

    private static List<String> labels(Node node) {
        return node.lookupAll(".label").stream().map(Label.class::cast).map(Label::getText).toList();
    }

    private static ComboBox<?> combo(Node root, String id) {
        return (ComboBox<?>) root.lookup("#" + id);
    }

    private static Button button(Node root, String id) {
        return (Button) root.lookup("#" + id);
    }

    private static void await(Callable<Boolean> condition) throws Exception {
        long deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10);
        while (!fx(condition)) {
            if (System.nanoTime() > deadline) {
                throw new AssertionError("Timed out waiting for the JavaFX operation.");
            }
            Thread.sleep(20);
        }
    }

    private static <T> T fx(Callable<T> work) throws Exception {
        FutureTask<T> task = new FutureTask<>(work);
        Platform.runLater(task);
        return task.get(10, TimeUnit.SECONDS);
    }

    private static final class FakeClient extends BackendClient {
        private final Instant now = Instant.parse("2026-11-07T20:00:00Z");
        private ApiModels.ProductRequest saved;
        private ApiModels.ShelfLifeRequest inference;
        private String historyType;
        private String opened;

        FakeClient() {
            super("http://127.0.0.1:1");
        }

        @Override
        public ApiModels.Capabilities capabilities() {
            return new ApiModels.Capabilities(List.of(15), 60, List.of("S1"), 1000,
                    List.of(new ApiModels.ProductCategory("FRESH_POULTRY_AEROBIC", "Fresh poultry",
                            new ApiModels.Range(1, 4, 2), new ApiModels.Range(0.1, 1, 1),
                            new ApiModels.Range(0, 30, 4))), 10);
        }

        @Override
        public List<ApiModels.Dataset> datasets() {
            return List.of(new ApiModels.Dataset("d1", "Room", "room.csv", "READY", null, List.of("S1"), 121,
                    121, new ApiModels.TimeRange("2024-09-02T09:35:25", "2024-09-02T11:35:25"),
                    now, null, null, null));
        }

        @Override
        public List<ApiModels.Product> products() {
            return List.of();
        }

        @Override
        public ApiModels.Product createProduct(ApiModels.ProductRequest request) {
            saved = request;
            return new ApiModels.Product("p1", request.name(), request.category(), request.initialLogCount(),
                    request.physiologicalStateAlpha0(), request.temperatureSource(), request.notes(), "ACTIVE",
                    request.version() == null ? 1 : request.version() + 1, now, now);
        }

        @Override
        public ApiModels.Product updateProduct(String id, ApiModels.ProductRequest request) {
            assertThat(id).isEqualTo("p1");
            return createProduct(request);
        }

        @Override
        public ApiModels.ShelfLifeResult shelfLife(ApiModels.ShelfLifeRequest request) {
            inference = request;
            return result();
        }

        private ApiModels.ShelfLifeResult result() {
            return new ApiModels.ShelfLifeResult("s1", "SHELF_LIFE", now, "p1", saved.name(), saved.category(),
                    saved.temperatureSource(), inference.futureTemperatureC() == null ? 4 : inference.futureTemperatureC(),
                    60, 0.2, "LOW", 2.5, false, new ApiModels.ShelfLifeFactors(12, 6.0, 4.0, 0.3),
                    2, List.of("INTERPOLATED"), List.of("Not a safety guarantee"),
                    new ApiModels.ShelfLifeModel("poultry", "v1", "10.example/model", "0.1"), 15);
        }

        @Override
        public ApiModels.PredictionPage predictionHistory(String type, Instant from, Instant to, int page) {
            historyType = type;
            return new ApiModels.PredictionPage(List.of(new ApiModels.PredictionSummary("s1", "SHELF_LIFE", now,
                    "d1", "Room", "S1", "p1", saved.name(), "60 hours", "v1")), 0, 50, 1);
        }

        @Override
        public ApiModels.ShelfLifeResult savedShelfLife(String id) {
            opened = id;
            return result();
        }
    }
}
