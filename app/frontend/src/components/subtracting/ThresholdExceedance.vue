<template>
    <div class="threshold-exceedance-page container-fluid px-0">
        <div class="logo-section mb-4">
            <LogoLine
                :logos="[
                    { src: '/logos/sztaki_logo.svg', alt: 'Sztaki Logo' },
                    { src: '/logos/hs_logo.png', alt: 'HS Logo' },
                ]"
            />
        </div>

        <BackButton :prevPage="'surrogate'" :changePage="changePage" />

        <!-- Monitoring Data Setup -->
        <div class="card-pro content-card mb-4 mt-4">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-broadcast-pin fs-4 me-2 text-primary"></i>
                <h2 class="h4 mb-0">Monitoring Period Setup</h2>
            </div>

            <p class="text-muted mb-4">
                Upload the input and output data of the monitoring period. The effects of the selected features are removed
                from them and compared with the training data (the healthy reference). A timestamp column
                (<code>Datetime</code>, <code>time</code>, ...) or a timestamp index becomes the time axis of the plots.
            </p>

            <div class="row g-4">
                <div class="col-md-6">
                    <div class="upload-zone p-3 border rounded bg-light">
                        <div class="d-flex align-items-center justify-content-between mb-2">
                            <span class="fw-bold">Input Data (.csv)</span>
                            <InputLoader :socket="socket" @load-file="loadInput" :fileType="'.csv'" :loadType="'subtract_input'" />
                        </div>
                        <div v-if="inputColumns.length" class="small text-success d-flex align-items-center">
                            <i class="bi bi-check-circle-fill me-1"></i>
                            Loaded{{ subtractPage.inputFile ? `: ${subtractPage.inputFile}` : "" }} ({{ subtractPage.input.rows }} rows)
                        </div>
                    </div>
                </div>
                <div class="col-md-6">
                    <div class="upload-zone p-3 border rounded bg-light">
                        <div class="d-flex align-items-center justify-content-between mb-2">
                            <span class="fw-bold">Output Data (.csv)</span>
                            <InputLoader :socket="socket" @load-file="loadOutput" :fileType="'.csv'" :loadType="'subtract_output'" />
                        </div>
                        <div v-if="outputColumns.length" class="small text-success d-flex align-items-center">
                            <i class="bi bi-check-circle-fill me-1"></i>
                            Loaded{{ subtractPage.outputFile ? `: ${subtractPage.outputFile}` : "" }} ({{ subtractPage.output.rows }} rows)
                        </div>
                    </div>
                </div>
            </div>

            <!-- Training vs. monitoring columns -->
            <div v-if="columnErrors.length" class="alert alert-danger mt-4 mb-0 small">
                <div class="fw-bold mb-1"><i class="bi bi-x-octagon-fill me-1"></i> The monitoring data don't match the model</div>
                <ul class="mb-0 ps-3">
                    <li v-for="msg in columnErrors" :key="msg">{{ msg }}</li>
                </ul>
            </div>
            <div v-if="columnWarnings.length" class="alert alert-warning mt-3 mb-0 small">
                <div class="fw-bold mb-1"><i class="bi bi-exclamation-triangle-fill me-1"></i> Differences from the training data</div>
                <ul class="mb-0 ps-3">
                    <li v-for="msg in columnWarnings" :key="msg">{{ msg }}</li>
                </ul>
            </div>
        </div>

        <!-- Configuration Card -->
        <div class="card-pro content-card mb-4">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-sliders fs-4 me-2 text-primary"></i>
                <h2 class="h4 mb-0">Analysis Configuration</h2>
            </div>

            <div class="row g-4">
                <div class="col-md-6">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Available Features
                        <Tooltip content="<p>The model's training features. The effects of the checked ones are removed from the monitoring outputs.</p>" />
                    </label>
                    <div class="scroll-area border rounded p-2 bg-white" v-if="subtractPage.modelInputs.length > 0">
                        <div v-for="name in subtractPage.modelInputs" :key="name" class="custom-check">
                            <input type="checkbox" :id="'sub-' + name" :value="name" v-model="subtractPage.selectedFeatures" />
                            <label :for="'sub-' + name">
                                {{ name }}
                                <span v-if="inputColumns.length && !inputColumns.includes(name)" class="badge bg-danger ms-1">missing in monitoring</span>
                            </label>
                        </div>
                    </div>
                    <div v-else class="text-center py-4 text-muted border rounded bg-light border-dashed">
                        Train or load a model first.
                    </div>
                </div>
                <div class="col-md-6">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Outputs To Plot
                        <Tooltip content="<p>Outputs shown in the remained-effects plot, one panel each. The alarm uses all outputs.</p>" />
                    </label>
                    <div class="scroll-area border rounded p-2 bg-white" v-if="subtractPage.modelOutputs.length > 0">
                        <div v-for="name in subtractPage.modelOutputs" :key="name" class="custom-check">
                            <input type="checkbox" :id="'out-' + name" :value="name" v-model="subtractPage.plotOutputs" />
                            <label :for="'out-' + name">
                                {{ name }}
                                <span v-if="outputColumns.length && !outputColumns.includes(name)" class="badge bg-danger ms-1">missing in monitoring</span>
                            </label>
                        </div>
                    </div>
                    <div v-else class="text-center py-4 text-muted border rounded bg-light border-dashed">
                        Train or load a model first.
                    </div>
                </div>
            </div>

            <div class="row g-4 mt-1">
                <div class="col-md-3">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Band: Lower
                        <Tooltip content="<p>Lower quantile of the reference band (blue): the range of the training data's remained effects.</p>" />
                    </label>
                    <input type="number" class="form-control" v-model.number="subtractPage.bandLow" step="0.01" min="0" max="1" />
                </div>
                <div class="col-md-3">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Band: Upper
                        <Tooltip content="<p>Upper quantile of the reference band.</p>" />
                    </label>
                    <input type="number" class="form-control" v-model.number="subtractPage.bandHigh" step="0.01" min="0" max="1" />
                </div>
                <div class="col-md-3">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Warning Width
                        <Tooltip content="<p>Width of the yellow warning region above and below the reference band, as a fraction of the band's width (ratio). Monitoring values beyond it are alerts (red ×).</p>" />
                    </label>
                    <input type="number" class="form-control" v-model.number="subtractPage.ratio" step="0.05" min="0" />
                </div>
                <div class="col-md-3">
                    <label class="form-label fw-bold d-flex align-items-center gap-1">
                        Alert Threshold
                        <Tooltip content="<p>The outlier alarm is raised if more than this fraction of the monitoring measurements are outliers (healthy data give about 1%).</p>" />
                    </label>
                    <input type="number" class="form-control" v-model.number="subtractPage.threshold" step="0.01" min="0" max="1" />
                </div>
            </div>

            <div class="mt-4 pt-3 border-top d-flex justify-content-center">
                <button class="btn-pro px-5" @click="analyze" :disabled="isAnalyzing || !canAnalyze">
                    <span v-if="isAnalyzing" class="btn-spinner"></span>
                    <i v-else class="bi bi-shield-check"></i>
                    {{ isAnalyzing ? "Analyzing…" : "Remove Effects And Detect Exceedance" }}
                </button>
            </div>
        </div>

        <!-- Remained effects over time -->
        <div v-if="subtractPage.plot" class="card-pro content-card mb-4 border-primary shadow-sm">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-activity fs-4 me-2 text-primary"></i>
                <h2 class="h4 mb-0">Remained Effects Over Time</h2>
                <Tooltip class="ms-2" content="<p>Monitoring outputs after the removal of the selected features' effects. Blue: reference band of the training data; yellow: warning region; red ×: alert.</p>" />
                <div class="ms-auto">
                    <OutputLoader
                        :title="'Export Analyzed Data'"
                        :loading="isSavingSubtracted"
                        @save-file="saveSubtracted"
                    />
                </div>
            </div>
            <div class="plot-container">
                <img :src="subtractPage.plot" class="img-fluid plot-img" alt="Remained effects over time" />
            </div>
        </div>

        <!-- Outlier alarm -->
        <div v-if="subtractPage.errorRatio !== null && subtractPage.errorRatio !== undefined" class="card-pro content-card mb-4">
            <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
                <i class="bi bi-exclamation-octagon fs-4 me-2" :class="subtractPage.alert ? 'text-danger' : 'text-success'"></i>
                <h2 class="h4 mb-0">Outlier Alarm</h2>
                <Tooltip class="ms-2" content="<p>A monitoring measurement is an outlier if its joint distance from the reference exceeds the χ² limit (level 1%). The alarm is raised if the outlier ratio exceeds the alert threshold.</p>" />
            </div>

            <div class="p-4 rounded border text-center mb-4" :class="subtractPage.alert ? 'bg-light-danger border-danger' : 'bg-light-success border-success'">
                <label class="text-muted small text-uppercase fw-bold d-block mb-1">
                    {{ subtractPage.alert ? "Alert" : "No alert" }} · Outlier Ratio
                </label>
                <span class="h2 mb-0 fw-bold" :class="subtractPage.alert ? 'text-danger' : 'text-success'">
                    {{ (subtractPage.errorRatio * 100).toFixed(2) }}%
                </span>
            </div>

            <div v-if="subtractPage.alertPlot" class="plot-container mb-4">
                <img :src="subtractPage.alertPlot" class="img-fluid plot-img" alt="Outlier alarm" />
            </div>

            <template v-if="subtractPage.problematicRows">
                <div v-if="subtractPage.problematicRows.length > 0" class="table-responsive table-scroll">
                    <p class="small text-muted mb-2">
                        Marginal scores of the outlying measurements and their distance <code>d2</code>
                        <span v-if="subtractPage.problematicCount > subtractPage.problematicRows.length">
                            (first {{ subtractPage.problematicRows.length }} of {{ subtractPage.problematicCount }})
                        </span>.
                    </p>
                    <table class="table table-sm table-hover align-middle custom-table border">
                        <thead>
                            <tr>
                                <th v-for="key in Object.keys(subtractPage.problematicRows[0])" :key="key" class="text-end">{{ key }}</th>
                            </tr>
                        </thead>
                        <tbody>
                            <tr v-for="(row, index) in subtractPage.problematicRows" :key="index">
                                <td v-for="(val, key) in row" :key="key" class="text-end font-monospace">{{ formatValue(val) }}</td>
                            </tr>
                        </tbody>
                    </table>
                </div>
                <div v-else class="alert alert-success d-flex align-items-center py-4 mb-0">
                    <i class="bi bi-check-circle-fill fs-4 me-3"></i>
                    <div>
                        <h5 class="alert-heading mb-1">No outliers detected</h5>
                        <p class="mb-0">All monitoring measurements are within the reference limit.</p>
                    </div>
                </div>
            </template>
        </div>

        <!-- Detailed Statistics -->
        <div v-if="subtractPage.referenceStats || subtractPage.monitoringStats" class="row g-4 mb-4">
            <div class="col-lg-6" v-for="table in statsTables" :key="table.title">
                <div class="card-pro content-card h-100">
                    <div class="d-flex align-items-center justify-content-between mb-3 border-bottom pb-2">
                        <h3 class="h5 mb-0">{{ table.title }}</h3>
                        <button class="btn btn-sm btn-outline-pro" @click="table.save"><i class="bi bi-download"></i></button>
                    </div>
                    <div class="table-responsive">
                        <table class="table table-sm table-hover align-middle custom-table small border">
                            <thead>
                                <tr>
                                    <th v-for="key in Object.keys(table.rows[0] || {})" :key="key">
                                        <span v-if="key !== 'index'">{{ key }}</span>
                                    </th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="(row, rowIdx) in table.rows" :key="rowIdx">
                                    <td v-for="(val, key) in row" :key="key" :class="{ 'text-end font-monospace': key !== 'index' }">
                                        {{ formatValue(val, 4) }}
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </div>
            </div>
        </div>
    </div>
</template>

<script>
import BackButton from "../BackButton.vue";
import LogoLine from "../LogoLine.vue";
import InputLoader from "../InputLoader.vue";
import Tooltip from "../Tooltip.vue";
import OutputLoader from "../OutputLoader.vue";

function downloadCsv(csvData, filename) {
    const blob = new Blob([csvData], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
}

export default {
    components: {
        BackButton,
        LogoLine,
        InputLoader,
        Tooltip,
        OutputLoader,
    },
    props: {
        subtractPage: { type: Object, required: true },
        socket: { type: Object, required: true },
        changePage: { type: Function, required: true },
        sendInChunks: { type: Function, required: true },
    },
    emits: ["set-loading"],
    data() {
        return {
            isAnalyzing: false,
            isSavingSubtracted: false,
        };
    },
    computed: {
        inputColumns() {
            return this.subtractPage.input?.columns ?? [];
        },
        outputColumns() {
            return this.subtractPage.output?.columns ?? [];
        },
        // Problems that stop the analysis: model columns the monitoring data lack, or row counts that differ.
        columnErrors() {
            const errors = [];
            const { modelInputs, modelOutputs, input, output } = this.subtractPage;
            const missingIn = this.inputColumns.length ? modelInputs.filter((c) => !this.inputColumns.includes(c)) : [];
            const missingOut = this.outputColumns.length ? modelOutputs.filter((c) => !this.outputColumns.includes(c)) : [];
            if (missingIn.length) errors.push(`Input lacks the training feature(s): ${missingIn.join(", ")}`);
            if (missingOut.length) errors.push(`Output lacks the training label(s): ${missingOut.join(", ")}`);
            if (input?.rows != null && output?.rows != null && input.rows !== output.rows) {
                errors.push(`Input has ${input.rows} rows, output ${output.rows}: they must describe the same measurements.`);
            }
            return errors;
        },
        // Columns the model wasn't trained on: allowed, but not used.
        columnWarnings() {
            const { modelInputs, modelOutputs } = this.subtractPage;
            const warnings = [];
            const extraIn = modelInputs.length ? this.inputColumns.filter((c) => !modelInputs.includes(c)) : [];
            const extraOut = modelOutputs.length ? this.outputColumns.filter((c) => !modelOutputs.includes(c)) : [];
            if (extraIn.length) warnings.push(`Input column(s) not used by the model, ignored: ${extraIn.join(", ")}`);
            if (extraOut.length) warnings.push(`Output column(s) not predicted by the model, ignored: ${extraOut.join(", ")}`);
            return warnings;
        },
        canAnalyze() {
            return (
                this.inputColumns.length > 0 &&
                this.outputColumns.length > 0 &&
                this.columnErrors.length === 0 &&
                this.subtractPage.selectedFeatures.length > 0
            );
        },
        statsTables() {
            return [
                { title: "Reference Statistics", rows: this.subtractPage.referenceStats, save: this.saveReferenceStats },
                { title: "Monitoring Statistics", rows: this.subtractPage.monitoringStats, save: this.saveMonitoringStats },
            ].filter((t) => t.rows && t.rows.length);
        },
    },
    methods: {
        loadInput(event) {
            this.sendInChunks(event, "load_subtract_input", this.socket);
        },
        loadOutput(event) {
            this.sendInChunks(event, "load_subtract_output", this.socket);
        },
        analyze() {
            const { bandLow, bandHigh, ratio, threshold, selectedFeatures, plotOutputs } = this.subtractPage;
            if (!(bandLow >= 0 && bandLow < bandHigh && bandHigh <= 1)) {
                alert("The reference band needs two quantiles with 0 ≤ lower < upper ≤ 1.");
                return;
            }
            this.isAnalyzing = true;
            this.$emit("set-loading", true);
            this.socket.emit("threshold_exceed", {
                selected_features: selectedFeatures,
                outputs: plotOutputs,
                band: [bandLow, bandHigh],
                ratio,
                threshold,
            });
        },
        formatValue(val, digits = 3) {
            return typeof val === "number" ? val.toFixed(digits) : val;
        },
        saveSubtracted() {
            this.isSavingSubtracted = true;
            this.socket.emit("save_subtracted_data");
        },
        saveReferenceStats() {
            this.socket.emit("save_reference_stats");
        },
        saveMonitoringStats() {
            this.socket.emit("save_monitoring_stats");
        },
    },
    mounted() {
        this._handlers = {
            subtracted_data: (csvData) => {
                this.isSavingSubtracted = false;
                downloadCsv(csvData, "subtracted_data.csv");
            },
            reference_stats: (csvData) => downloadCsv(csvData, "reference_statistics.csv"),
            monitoring_stats: (csvData) => downloadCsv(csvData, "monitoring_statistics.csv"),
            subtract_data: () => {
                this.isAnalyzing = false;
            },
            error: () => {
                this.isAnalyzing = false;
                this.isSavingSubtracted = false;
            },
        };
        for (const [event, handler] of Object.entries(this._handlers)) this.socket.on(event, handler);
    },
    beforeUnmount() {
        for (const [event, handler] of Object.entries(this._handlers)) this.socket.off(event, handler);
    },
};
</script>

<style scoped>
.threshold-exceedance-page {
    max-width: 1000px;
    margin: 0 auto;
}

.content-card {
    padding: var(--spacing-lg);
}

.scroll-area {
    max-height: 200px;
    overflow-y: auto;
}

.table-scroll {
    max-height: 400px;
    overflow-y: auto;
}

.custom-check {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 0.4rem 0.75rem;
    border-radius: 6px;
    transition: background 0.2s ease;
    cursor: pointer;
}

.custom-check:hover {
    background-color: var(--secondary);
}

.custom-check input {
    margin: 0;
    cursor: pointer;
    width: 1.1rem;
    height: 1.1rem;
    accent-color: var(--primary);
}

.custom-check label {
    margin: 0;
    cursor: pointer;
    font-size: 0.9rem;
    color: var(--text-main);
    flex-grow: 1;
}

.plot-container {
    background: white;
    padding: var(--spacing-md);
    border-radius: var(--radius);
    border: 1px solid var(--border-color);
    box-shadow: 0 4px 12px rgba(0,0,0,0.05);
    display: flex;
    justify-content: center;
    overflow: hidden;
}

.plot-img {
    object-fit: contain;
}

.bg-light-danger {
    background-color: rgba(220, 53, 69, 0.05);
}

.bg-light-success {
    background-color: rgba(25, 135, 84, 0.05);
}

.font-monospace {
    font-family: SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace;
    font-size: 0.9em;
}

.custom-table thead th {
    background-color: var(--secondary);
    font-size: 0.7rem;
    text-transform: uppercase;
    color: var(--text-muted);
}

.btn-spinner {
    width: 14px;
    height: 14px;
    border-radius: 50%;
    border: 2px solid rgba(127, 127, 127, 0.35);
    border-top-color: currentColor;
    animation: btn-spin 0.7s linear infinite;
    display: inline-block;
}

@keyframes btn-spin {
    to { transform: rotate(360deg); }
}
</style>
