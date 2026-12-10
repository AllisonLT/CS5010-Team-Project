package edu.northeastern.cs5010.desktop.ui;

import edu.northeastern.cs5010.desktop.client.ApiModels;
import edu.northeastern.cs5010.desktop.client.BackendClient;
import javafx.beans.property.ReadOnlyStringWrapper;
import javafx.geometry.Pos;
import javafx.scene.Node;
import javafx.scene.control.Alert;
import javafx.scene.control.Button;
import javafx.scene.control.ButtonType;
import javafx.scene.control.CheckBox;
import javafx.scene.control.ComboBox;
import javafx.scene.control.Label;
import javafx.scene.control.ScrollPane;
import javafx.scene.control.TableColumn;
import javafx.scene.control.TableView;
import javafx.scene.control.TextArea;
import javafx.scene.control.TextField;
import javafx.scene.control.TitledPane;
import javafx.scene.control.Tooltip;
import javafx.scene.layout.GridPane;
import javafx.scene.layout.HBox;
import javafx.scene.layout.VBox;
import javafx.util.StringConverter;
import javafx.util.Duration;

import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;
import java.time.temporal.ChronoUnit;
import java.util.List;
import java.util.Locale;
import java.util.function.Function;

/** Product editing and the existing poultry shelf-life workflow, exclusively through API A. */
final class ShelfLifeView {
    private static final DateTimeFormatter TIME = DateTimeFormatter.ofPattern("uuuu-MM-dd HH:mm")
            .withResolverStyle(ResolverStyle.STRICT);
    private final BackendClient client;
    private final VBox page = Views.page("Products & Shelf Life");
    private final TableView<ApiModels.Product> products = new TableView<>();
    private final TextField name = new TextField();
    private final ComboBox<ApiModels.ProductCategory> category = new ComboBox<>();
    private final TextField initial = new TextField();
    private final TextField alpha = new TextField();
    private final TextArea notes = new TextArea();
    private final CheckBox linked = new CheckBox("Link temperature history");
    private final ComboBox<ApiModels.Dataset> dataset = new ComboBox<>();
    private final ComboBox<String> sensor = new ComboBox<>();
    private final TextField start = new TextField();
    private final TextField end = new TextField();
    private final TextField future = new TextField();
    private final Button save = new Button("Save product");
    private final Button delete = new Button("Delete product");
    private final Button estimate = new Button("Estimate shelf life");
    private final Button fresh = new Button("New product");
    private final Button reload = new Button("Reload");
    private final Label status = Views.wrapped("");
    private final Label problem = Views.wrapped("");
    private final VBox results = new VBox(8);
    private final GridPane editor = new GridPane();
    private ApiModels.Product selected;
    private boolean filling;
    private boolean dirty;
    private boolean busy;
    private boolean loaded;

    ShelfLifeView(BackendClient client) {
        this.client = client;
        products.setId("products");
        name.setId("product-name");
        initial.setId("initial-count");
        alpha.setId("physiological-state-alpha0");
        linked.setId("link-history");
        dataset.setId("product-dataset");
        save.setId("save-product");
        estimate.setId("estimate-shelf-life");
        future.setId("future-temperature");
        results.setId("shelf-life-result");
        products.getColumns().add(column("Product", ApiModels.Product::name));
        products.getColumns().add(column("Category", ApiModels.Product::category));
        products.getColumns().add(column("Temperature source", p -> p.temperatureSource() == null
                ? "Not linked" : p.temperatureSource().sensorId()));
        products.setColumnResizePolicy(TableView.CONSTRAINED_RESIZE_POLICY_FLEX_LAST_COLUMN);
        products.setPrefHeight(140);
        products.setPlaceholder(new Label("No products. Create a new product below."));
        products.getSelectionModel().selectedItemProperty().addListener((obs, old, value) -> {
            if (filling) {
                return;
            }
            if (discard()) {
                populate(value);
            } else {
                filling = true;
                products.getSelectionModel().select(old);
                filling = false;
            }
        });
        category.setConverter(converter(ApiModels.ProductCategory::label));
        dataset.setConverter(converter(d -> d.displayName() + " (" + d.id() + ")"));
        category.valueProperty().addListener((obs, old, value) -> {
            if (!filling && value != null) {
                initial.setText(Double.toString(value.initialLogCount().defaultValue()));
                alpha.setText(Double.toString(value.physiologicalStateAlpha0().defaultValue()));
            }
            changed();
        });
        dataset.valueProperty().addListener((obs, old, value) -> {
            sensor.getItems().setAll(value == null ? List.of() : value.sensorIds());
            sensor.getSelectionModel().selectFirst();
            if (!filling) {
                start.setText(value == null ? "" : minuteCeiling(value.timeRange().start()).format(TIME));
                end.setText(value == null ? "" : minuteCeiling(value.timeRange().end()).format(TIME));
            }
            changed();
        });
        linked.selectedProperty().addListener((obs, old, value) -> changed());
        sensor.valueProperty().addListener((obs, old, value) -> changed());
        for (TextField field : List.of(name, initial, alpha, start, end)) {
            field.textProperty().addListener((obs, old, value) -> changed());
        }
        notes.textProperty().addListener((obs, old, value) -> changed());
        future.textProperty().addListener((obs, old, value) -> {
            results.getChildren().clear();
            validate();
        });
        notes.setPrefRowCount(2);
        notes.setWrapText(true);
        start.setPromptText("yyyy-MM-dd HH:mm");
        end.setPromptText("yyyy-MM-dd HH:mm");
        future.setPromptText("Blank: last actual reading");
        future.setPrefColumnCount(22);
        editor.setHgap(8);
        editor.setVgap(8);
        editor.addRow(0, new Label("Name"), name);
        editor.addRow(1, new Label("Category"), category);
        GridPane microbiology = new GridPane();
        microbiology.setHgap(8);
        microbiology.setVgap(8);
        microbiology.addRow(0, microbiologyLabel("Initial count (log10 CFU/g)", initial,
                "Assumed microbial count at the beginning of the linked temperature history, on a base-10 "
                        + "logarithmic scale. A value of 2.0 represents 100 colony-forming units (CFU) per "
                        + "sampling unit. This is a model input, not a measurement from temperature sensors."),
                initial);
        microbiology.addRow(1, microbiologyLabel("Physiological state alpha0", alpha,
                "Dimensionless initial adaptation of the microorganisms to their environment. "
                        + "A value of 1.0 assumes fully adapted cells with no initial growth lag; lower values "
                        + "model a longer adaptation phase before growth. This is an assumed model input."),
                alpha);
        TitledPane advanced = new TitledPane("Advanced microbiology settings", microbiology);
        advanced.setId("advanced-microbiology");
        advanced.setExpanded(false);
        editor.add(advanced, 0, 2, 2, 1);
        editor.addRow(3, new Label("Notes"), notes);
        editor.addRow(4, linked);
        editor.addRow(5, new Label("Dataset"), dataset);
        editor.addRow(6, new Label("Sensor"), sensor);
        editor.addRow(7, new Label("Window start (dataset time)"), start);
        editor.addRow(8, new Label("Window end (dataset time)"), end);
        editor.addRow(9, new Label("Future temperature (C)"), future);
        fresh.setOnAction(e -> {
            if (discard()) {
                filling = true;
                products.getSelectionModel().clearSelection();
                filling = false;
                populate(null);
            }
        });
        reload.setOnAction(e -> {
            if (discard()) {
                load();
            }
        });
        save.setOnAction(e -> save());
        delete.setOnAction(e -> delete());
        estimate.setOnAction(e -> estimate());
        problem.setStyle("-fx-text-fill: #b00020;");
        page.getChildren().addAll(products, new HBox(8, fresh, reload, delete), editor,
                Views.wrapped("Save edits before estimating. Windows use whole minutes in the dataset's own time, "
                        + "not your computer's timezone. The backend checks history length, gaps and model support."),
                new HBox(8, save, estimate), problem, status, results);
        load();
    }

    Node node() {
        ScrollPane scroll = new ScrollPane(page);
        scroll.setFitToWidth(true);
        return scroll;
    }

    private void load() {
        String id = selected == null ? null : selected.id();
        setBusy(true, "Loading products and datasets...");
        Async.run(() -> new Loaded(client.capabilities(), client.datasets(), client.products()), data -> {
            filling = true;
            category.getItems().setAll(data.capabilities().productCategories());
            dataset.getItems().setAll(data.datasets().stream().filter(d -> "READY".equals(d.status())).toList());
            products.getItems().setAll(data.products());
            ApiModels.Product match = data.products().stream().filter(p -> p.id().equals(id)).findFirst().orElse(null);
            products.getSelectionModel().select(match);
            loaded = true;
            populate(match);
            filling = false;
            setBusy(false, "Loaded. Interior gaps up to " + data.capabilities().shelfLifeMaxGapMinutes()
                    + " minutes may be interpolated by the model.");
        }, error -> fail(error, "Could not reload. Check the connection, then click Reload."));
    }

    private void populate(ApiModels.Product product) {
        boolean wasFilling = filling;
        filling = true;
        selected = product;
        category.setValue(product == null ? category.getItems().stream().findFirst().orElse(null)
                : category.getItems().stream().filter(c -> c.code().equals(product.category())).findFirst().orElse(null));
        name.setText(product == null ? "" : product.name());
        initial.setText(product == null ? defaultValue(true) : Double.toString(product.initialLogCount()));
        alpha.setText(product == null ? defaultValue(false) : Double.toString(product.physiologicalStateAlpha0()));
        notes.setText(product == null || product.notes() == null ? "" : product.notes());
        ApiModels.TemperatureSource source = product == null ? null : product.temperatureSource();
        linked.setSelected(source != null);
        dataset.setValue(source == null ? null : dataset.getItems().stream()
                .filter(d -> d.id().equals(source.datasetId())).findFirst().orElse(null));
        sensor.setValue(source == null ? null : source.sensorId());
        start.setText(source == null ? "" : LocalDateTime.parse(source.start()).format(TIME));
        end.setText(source == null ? "" : LocalDateTime.parse(source.end()).format(TIME));
        future.clear();
        results.getChildren().clear();
        dirty = false;
        filling = wasFilling;
        validate();
    }

    private String defaultValue(boolean count) {
        if (category.getValue() == null) {
            return "";
        }
        return Double.toString((count ? category.getValue().initialLogCount()
                : category.getValue().physiologicalStateAlpha0()).defaultValue());
    }

    private void changed() {
        if (!filling) {
            dirty = true;
            results.getChildren().clear();
            validate();
        }
    }

    private void validate() {
        if (filling) {
            return;
        }
        String issue = productProblem(name.getText(), category.getValue(), initial.getText(), alpha.getText(),
                notes.getText());
        if (issue == null && linked.isSelected()) {
            issue = sourceProblem(dataset.getValue(), sensor.getValue(), start.getText(), end.getText());
        }
        save.setDisable(busy || !loaded || !dirty || issue != null);
        delete.setDisable(busy || selected == null);
        fresh.setDisable(busy || !loaded);
        reload.setDisable(busy);
        editor.setDisable(busy || !loaded);
        products.setDisable(busy);
        boolean noSource = !linked.isSelected();
        for (Node node : List.of(dataset, sensor, start, end)) {
            node.setDisable(noSource);
        }
        if (issue == null) {
            issue = futureProblem(future.getText(), category.getValue());
        }
        if (issue == null && (dirty || selected == null)) {
            issue = "Save the product before estimating.";
        }
        if (issue == null && noSource) {
            issue = "Link a dataset and save the product before estimating.";
        }
        estimate.setDisable(busy || !loaded || issue != null);
        problem.setText(issue == null ? "" : issue);
    }

    private void save() {
        ApiModels.TemperatureSource source = linked.isSelected() ? new ApiModels.TemperatureSource(
                dataset.getValue().id(), sensor.getValue(), iso(start.getText()), iso(end.getText())) : null;
        ApiModels.ProductRequest request = new ApiModels.ProductRequest(name.getText().strip(),
                category.getValue().code(), Double.valueOf(initial.getText().strip()),
                Double.valueOf(alpha.getText().strip()), source, notes.getText().strip(),
                selected == null ? null : selected.version());
        String id = selected == null ? null : selected.id();
        setBusy(true, "Saving product...");
        Async.run(() -> id == null ? client.createProduct(request) : client.updateProduct(id, request), product -> {
            filling = true;
            products.getItems().removeIf(p -> p.id().equals(product.id()));
            products.getItems().add(product);
            products.getSelectionModel().select(product);
            filling = false;
            populate(product);
            setBusy(false, "Product saved.");
        }, error -> fail(error, "Save failed. Your edits are retained. For a version conflict, Reload before editing again."));
    }

    private void delete() {
        if (!confirm("Delete product \"" + selected.name() + "\"? Saved predictions remain in history.")) {
            return;
        }
        String id = selected.id();
        setBusy(true, "Deleting product...");
        Async.run(() -> {
            client.deleteProduct(id);
            return id;
        }, removed -> {
            filling = true;
            products.getSelectionModel().clearSelection();
            products.getItems().removeIf(p -> p.id().equals(removed));
            filling = false;
            populate(null);
            setBusy(false, "Product deleted.");
        }, error -> fail(error, "Could not delete the product."));
    }

    private void estimate() {
        ApiModels.ShelfLifeRequest request = new ApiModels.ShelfLifeRequest(selected.id(),
                future.getText().isBlank() ? null : Double.valueOf(future.getText().strip()));
        results.getChildren().clear();
        setBusy(true, "Estimating shelf life...");
        Async.run(() -> client.shelfLife(request), result -> {
            setBusy(false, "Saved to Prediction History.");
            results.getChildren().setAll(resultContent(result));
        }, error -> fail(error, "No estimate was produced. Check the reported error."));
    }

    private void setBusy(boolean value, String message) {
        busy = value;
        status.setText(message);
        validate();
    }

    private void fail(Throwable error, String message) {
        setBusy(false, message);
        Errors.show(error);
    }

    private boolean discard() {
        return !dirty || confirm("Discard unsaved product edits?");
    }

    private boolean confirm(String message) {
        Alert alert = new Alert(Alert.AlertType.CONFIRMATION, message, ButtonType.OK, ButtonType.CANCEL);
        if (page.getScene() != null) {
            alert.initOwner(page.getScene().getWindow());
        }
        return alert.showAndWait().orElse(ButtonType.CANCEL) == ButtonType.OK;
    }

    static String productProblem(String name, ApiModels.ProductCategory category, String initial, String alpha,
                                 String notes) {
        if (name.strip().isEmpty() || name.strip().length() > 100) {
            return "Enter a product name of 1 to 100 characters.";
        }
        if (category == null) {
            return "Choose a supported category.";
        }
        if (!inRange(initial, category.initialLogCount()) || !inRange(alpha, category.physiologicalStateAlpha0())) {
            return "Initial count and alpha0 must be finite numbers within category bounds: "
                    + category.initialLogCount().min() + " to " + category.initialLogCount().max()
                    + " and " + category.physiologicalStateAlpha0().min() + " to "
                    + category.physiologicalStateAlpha0().max() + ", respectively.";
        }
        return notes.strip().length() > 500 ? "Notes must not exceed 500 characters." : null;
    }

    static String sourceProblem(ApiModels.Dataset dataset, String sensor, String start, String end) {
        if (dataset == null || sensor == null || !"READY".equals(dataset.status())
                || !dataset.sensorIds().contains(sensor)) {
            return "Choose an available dataset and sensor, or unlink the unavailable temperature source.";
        }
        try {
            LocalDateTime first = LocalDateTime.parse(start.strip(), TIME);
            LocalDateTime last = LocalDateTime.parse(end.strip(), TIME);
            if (!first.isBefore(last)) {
                return "Window end must be after its start.";
            }
            if (first.isBefore(minuteCeiling(dataset.timeRange().start()))
                    || last.isAfter(minuteCeiling(dataset.timeRange().end()))) {
                return "The window must lie within the dataset's end-labeled minute range.";
            }
        } catch (DateTimeParseException e) {
            return "Enter window times as yyyy-MM-dd HH:mm (valid dates, whole minutes).";
        }
        return null;
    }

    static String futureProblem(String text, ApiModels.ProductCategory category) {
        if (text.isBlank()) {
            return null;
        }
        return category != null && inRange(text, category.validatedTemperatureRangeC()) ? null
                : "Future temperature must be a finite number within the category's validated temperature range.";
    }

    private static boolean inRange(String text, ApiModels.Range range) {
        try {
            double value = Double.parseDouble(text.strip());
            return Double.isFinite(value) && value >= range.min() && value <= range.max();
        } catch (NumberFormatException e) {
            return false;
        }
    }

    static LocalDateTime minuteCeiling(String text) {
        LocalDateTime time = LocalDateTime.parse(text);
        LocalDateTime floor = time.truncatedTo(ChronoUnit.MINUTES);
        return time.equals(floor) ? floor : floor.plusMinutes(1);
    }

    private static String iso(String text) {
        return LocalDateTime.parse(text.strip(), TIME).format(DateTimeFormatter.ISO_LOCAL_DATE_TIME);
    }

    static VBox resultContent(ApiModels.ShelfLifeResult r) {
        VBox content = new VBox(8);
        content.getChildren().addAll(Views.wrapped("Product: " + r.productName() + " (" + r.category() + ")"),
                Views.wrapped(String.format(Locale.ROOT, "Remaining shelf life: %.2f hours (%.2f days)",
                        r.remainingShelfLifeHours(), r.remainingShelfLifeHours() / 24)),
                Views.wrapped(String.format(Locale.ROOT, "Spoilage risk: %s | Shelf life used: %.1f%%",
                        r.spoilageRisk(), r.shelfLifeUsedFraction() * 100)),
                Views.wrapped(String.format(Locale.ROOT, "Estimated count: %.3f log10 CFU/g | Past spoilage level: %s",
                        r.estimatedLogCount(), r.pastSpoilageLevel() ? "Yes" : "No")),
                Views.wrapped("Assumed constant future temperature: " + Views.celsius(r.futureTemperatureC())),
                Views.wrapped("Actual history: " + r.temperatureSource().datasetId() + " / "
                        + r.temperatureSource().sensorId() + ", " + Views.naive(r.temperatureSource().start())
                        + " to " + Views.naive(r.temperatureSource().end())),
                Views.wrapped("Interpolated interior minutes: " + r.interpolatedMinutes()));
        GridPane factors = new GridPane();
        factors.setHgap(16);
        factors.setVgap(4);
        factors.addRow(0, new Label("Descriptive exposure factors"), new Label("Value"));
        factors.addRow(1, new Label("Minutes above 4 C"), new Label(text(r.factors().minutesAbove4C())));
        factors.addRow(2, new Label("Peak temperature"), new Label(Views.celsius(r.factors().peakTemperatureC())));
        factors.addRow(3, new Label("Mean temperature"), new Label(Views.celsius(r.factors().meanTemperatureC())));
        factors.addRow(4, new Label("Growth share above 4 C"), new Label(r.factors().growthShareAbove4C() == null
                ? "Not available" : String.format(Locale.ROOT, "%.1f%%", r.factors().growthShareAbove4C() * 100)));
        content.getChildren().add(factors);
        content.getChildren().add(Views.wrapped("Flags: " + (r.flags().isEmpty() ? "None" : String.join(", ", r.flags()))));
        r.limitations().forEach(limit -> content.getChildren().add(Views.wrapped(limit)));
        content.getChildren().addAll(Views.wrapped("Model: " + r.model().name() + " (" + r.model().version()
                + "), ML service " + r.model().mlServiceVersion() + ", DOI: " + r.model().citationDoi()),
                Views.wrapped("Prediction " + r.id() + " | " + Views.local(r.createdAt()) + " | " + r.durationMs() + " ms"));
        return content;
    }

    private static String text(Object value) {
        return value == null ? "Not available" : value.toString();
    }

    private static HBox microbiologyLabel(String title, TextField input, String description) {
        Label label = new Label(title);
        label.setLabelFor(input);
        Tooltip tooltip = new Tooltip(description);
        tooltip.setWrapText(true);
        tooltip.setMaxWidth(380);
        tooltip.setShowDelay(Duration.millis(200));
        Button info = new Button("i");
        info.setId(input.getId() + "-info");
        info.setAccessibleText("About " + title);
        info.setTooltip(tooltip);
        info.setStyle("-fx-font-size: 11; -fx-padding: 1 6 1 6;");
        HBox heading = new HBox(6, label, info);
        heading.setAlignment(Pos.CENTER_LEFT);
        return heading;
    }

    private static <T> StringConverter<T> converter(Function<T, String> label) {
        return new StringConverter<>() {
            @Override
            public String toString(T value) {
                return value == null ? "" : label.apply(value);
            }

            @Override
            public T fromString(String value) {
                throw new UnsupportedOperationException("Select an item from the list.");
            }
        };
    }

    private static TableColumn<ApiModels.Product, String> column(String title, Function<ApiModels.Product, String> value) {
        TableColumn<ApiModels.Product, String> column = new TableColumn<>(title);
        column.setCellValueFactory(cell -> new ReadOnlyStringWrapper(value.apply(cell.getValue())));
        return column;
    }

    private record Loaded(ApiModels.Capabilities capabilities, List<ApiModels.Dataset> datasets,
                          List<ApiModels.Product> products) {
    }
}
