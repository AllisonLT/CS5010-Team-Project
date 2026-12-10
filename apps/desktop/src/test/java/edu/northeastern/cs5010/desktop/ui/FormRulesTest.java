package edu.northeastern.cs5010.desktop.ui;

import edu.northeastern.cs5010.desktop.client.ApiModels;
import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

/** Screen rules that do not need a running JavaFX toolkit. */
class FormRulesTest {
    private static final ApiModels.ProductCategory POULTRY = new ApiModels.ProductCategory("FRESH_POULTRY_AEROBIC",
            "Poultry", new ApiModels.Range(1, 4, 2), new ApiModels.Range(0.1, 1, 1),
            new ApiModels.Range(0, 30, 4));

    @Test
    void productFormEnforcesCategoryBoundsAndFiniteValues() {
        assertThat(ShelfLifeView.productProblem("Batch", POULTRY, "2", "1", "")).isNull();
        assertThat(ShelfLifeView.productProblem(" ", POULTRY, "2", "1", "")).isNotNull();
        assertThat(ShelfLifeView.productProblem("Batch", null, "2", "1", "")).isNotNull();
        for (String value : List.of("NaN", "Infinity", "", "0", "4.1")) {
            assertThat(ShelfLifeView.productProblem("Batch", POULTRY, value, "1", "")).isNotNull();
        }
        assertThat(ShelfLifeView.productProblem("Batch", POULTRY, "2", "0.09", "")).isNotNull();
        assertThat(ShelfLifeView.productProblem("Batch", POULTRY, "2", "1", "x".repeat(501))).isNotNull();
        assertThat(ShelfLifeView.futureProblem("", POULTRY)).isNull();
        assertThat(ShelfLifeView.futureProblem("0", POULTRY)).isNull();
        assertThat(ShelfLifeView.futureProblem("30", POULTRY)).isNull();
        for (String value : List.of("NaN", "Infinity", "abc", "-1", "30.1")) {
            assertThat(ShelfLifeView.futureProblem(value, POULTRY)).isNotNull();
        }
    }

    @Test
    void productWindowUsesStrictDatesAndEndLabeledMinutes() {
        var dataset = new ApiModels.Dataset("d", "Room", "room.csv", "READY", null, List.of("S1"), 0, 0,
                new ApiModels.TimeRange("2024-02-29T09:35:25", "2024-02-29T11:35:25"),
                null, null, null, null);
        assertThat(ShelfLifeView.sourceProblem(dataset, "S1", "2024-02-29 09:36", "2024-02-29 11:36")).isNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, "S1", "2024-02-29 09:35", "2024-02-29 11:36")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, "S1", "2024-02-30 09:36", "2024-02-30 11:36")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, "S1", "2024-02-29 11:36", "2024-02-29 11:36")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, "S1", "2024-02-29 09:36", "2024-02-29 11:37")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, null, "", "")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(null, "S1", "", "")).isNotNull();
        assertThat(ShelfLifeView.sourceProblem(dataset, "missing", "", "")).isNotNull();
    }

    @Test
    void historyFiltersKeepShelfLifeSeparateFromForecasts() {
        assertThat(PredictionHistoryView.filterType(0)).isNull();
        assertThat(PredictionHistoryView.filterType(1)).isEqualTo("TEMPERATURE_FORECAST");
        assertThat(PredictionHistoryView.filterType(2)).isEqualTo("SHELF_LIFE");
    }

    @Test
    void forecastFormChecksEveryInput() {
        assertThat(ForecastView.problem(false, List.of(15), "10", true, "")).isEqualTo("Choose a dataset and sensor.");
        assertThat(ForecastView.problem(true, List.of(), "10", true, "")).isEqualTo("Choose at least one horizon.");
        assertThat(ForecastView.problem(true, List.of(15), "abc", true, "")).isEqualTo("The threshold must be a number.");
        assertThat(ForecastView.problem(true, List.of(15), "99", true, ""))
                .isEqualTo("The threshold must be between -50 and 60 °C.");
        assertThat(ForecastView.problem(true, List.of(15), "10", false, "2024-09-09T14:00"))
                .isEqualTo("Enter the forecast time as yyyy-MM-dd HH:mm.");
        assertThat(ForecastView.problem(true, List.of(15, 60), " 10.5 ", false, "2024-09-09 14:00")).isNull();
        assertThat(ForecastView.problem(true, List.of(30), "-4", true, "")).isNull();
    }

    @Test
    void warningPrefixDoesNotRelyOnColor() {
        assertThat(ForecastView.prefix("IMMINENT")).isEqualTo("!! ");
        assertThat(ForecastView.prefix("ADVISORY")).isEqualTo("! ");
        assertThat(ForecastView.prefix("NONE")).isEmpty();
    }

    @Test
    void errorRowsAreDescribedForTheDialog() {
        assertThat(Errors.describe(new ApiModels.FieldError("Date", 2, "'2024-09-02' is not dd.mm.yyyy")))
                .isEqualTo("Line 2, Date: '2024-09-02' is not dd.mm.yyyy");
        assertThat(Errors.describe(new ApiModels.FieldError("file", null, "The file is empty")))
                .isEqualTo("The file is empty");
    }

    @Test
    void datasetStatusLabels() {
        assertThat(DatasetsView.statusText("MISSING_FILE")).isEqualTo("File missing");
        assertThat(DatasetsView.statusText("READY")).isEqualTo("Ready");
    }
}
