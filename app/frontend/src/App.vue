<script setup>
import LogoBar from "./components/LogoBar.vue";
import ImageLightbox from "./components/ImageLightbox.vue";
import MeasurementsPage from "./components/surrogate/MeasurementsPage.vue";
import ParamPage from "./components/surrogate/ParamPage.vue";
import ParamPageDD from "./components/subtracting/ParamPageDD.vue";
import Sidebar from "./components/Sidebar.vue";
import SurrogatePage from "./components/surrogate/SurrogatePage.vue";
import UpdatePage from "./components/UpdatePage.vue";
import UqPage from "./components/UqPage.vue";
import MeasurementsPageMulti from "./components/multiModel/MeasurementsPageMulti.vue";
import UploadPage from "./components/UploadPage.vue";
import HomePage from "./components/HomePage.vue";
import InfoPage from "./components/InfoPage.vue";
import ConfirmDialog from "./components/ConfirmDialog.vue";
import SampleQoIPage from "./components/surrogate/SampleQoIPage.vue";
import CompareMeasurement from "./components/CompareMeasurement.vue";
import Exploratory from "./components/subtracting/Exploratory.vue";
import ThresholdExceedance from "./components/subtracting/ThresholdExceedance.vue";
import VariableInversionPage from "./components/VariableInversionPage.vue";
import LoadingIndicator from "./components/LoadingIndicator.vue";
</script>
<template>
    <div class="app-container" :class="{ loading: isLoading }">
        <div class="app-background"></div>
        <LoadingIndicator />
        <LogoBar></LogoBar>
        <Sidebar
            :mode="mode"
            :activePage="activePage"
            :completedPages="completedPages"
            @change-page="changePage"
            @change-mode="changeMode"
        />
        <div class="main-content">
            <HomePage
                v-if="mode === 'home'"
                v-model:mode="mode"
                v-model:activePage="activePage"
                :socket="socket"
                @update-mode="changeMode"
            />
            <InfoPage
                v-if="activePage === 'info'"
                v-model:mode="mode"
                v-model:activePage="activePage"
                :socket="socket"
                :changePage="changePage"
                @set-loading="setLoading"
            />
            <UploadPage
                v-if="activePage === 'upload'"
                v-model:uploadPage="uploadPage"
                v-model:mode="mode"
                :socket="socket"
                :addPageDone="addPageDone"
                :changePage="changePage"
                :sendInChunks="sendInChunks"
            />
            <ParamPage
                v-if="activePage === 'variables' && (mode === 'surrogate' || mode === 'mosaic' || mode === 'inverse')"
                v-model:variablePage="variablePage"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :sendInChunks="sendInChunks"
            />
            <SampleQoIPage
                v-if="activePage === 'sample'"
                v-model:variablePage="variablePage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :sendInChunks="sendInChunks"
            />
            <ParamPageDD
                v-if="activePage === 'variables' && mode === 'subtracting'"
                v-model:variablePage="variablePage"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :sendInChunks="sendInChunks"
            />
            <Exploratory
                v-if="activePage === 'exploratory'"
                :mode="mode"
                :variablePage="variablePage"
                :socket="socket"
                :convertToBase64="convertToBase64"
                :changePage="changePage"
            />
            <SurrogatePage
                v-if="activePage === 'surrogate'"
                v-model:surrogatePage="surrogatePage"
                :mode="mode"
                :variablePage="variablePage"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
            />
            <VariableInversionPage
                v-if="activePage === 'inversion'"
                v-model:variableInversionPage="variableInversionPage"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :convertToBase64="convertToBase64"
                @set-loading="setLoading"
            />
            <UqPage
                v-if="activePage === 'uq'"
                v-model:uqPage="uqPage"
                :variablePage="variablePage"
                :surrogatePage="surrogatePage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :isLoading="isLoading"
                @set-loading="setLoading"
            />
            <ThresholdExceedance
                v-if="activePage === 'thresholdExceedance'"
                v-model:subtractPage="subtractPage"
                :socket="socket"
                :changePage="changePage"
                :sendInChunks="sendInChunks"
                @set-loading="setLoading"
            />
            <MeasurementsPage
                v-if="activePage === 'measurements' && mode !== 'multiModel'"
                v-model:measurementsPage="measurementsPage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :sendInChunks="sendInChunks"
            />
            <MeasurementsPageMulti
                v-if="activePage === 'measurements' && mode === 'multiModel'"
                v-model:measurementsPage="measurementsPage"
                :uploadPage="uploadPage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
            />
            <CompareMeasurement
                v-if="activePage === 'compare'"
                v-model:measurementsPage="measurementsPage"
                :qoi="Object.keys(variablePage.qoiTable)"
                :measured="Object.keys(measurementsPage.zmean)"
                :mode="mode"
                :nextPage="mode === 'inverse' ? 'inversion' : 'update'"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
            />
            <UpdatePage
                v-if="activePage === 'update'"
                v-model:updatePage="updatePage"
                :uploadPage="uploadPage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :isLoading="isLoading"
                @set-loading="setLoading"
            />
            <ClimateResilience
                v-if="activePage === 'climate'"
                v-model:climateResiliencePage="climateResiliencePage"
                :mode="mode"
                :socket="socket"
                :changePage="changePage"
                :addPageDone="addPageDone"
                :isLoading="isLoading"
                @set-loading="setLoading"
            />
        </div>
        <div class="footer">
            <img
                alt="Logo"
                class="img-fluid"
                style="max-height: 5vh; margin: 0.5rem"
            />
            <p>
                © 2025 Main developer: SZTAKI
            </p>
            <p>Version: Beta 1.0</p>
            <p>Last Updated: 2026-11-18</p>
        </div>
        <ImageLightbox />
        <Teleport to="body">
            <ConfirmDialog
                v-if="showConfirm"
                :visible="true"
                message="Are you sure you want to change mode? ALL progress will be lost."
                @confirm="confirmChangeMode"
                @cancel="cancelChangeMode"
            ></ConfirmDialog>
        </Teleport>
    </div>
</template>

<script>
import socket from "./socket";
import ClimateResilience from "./components/climateResilience/ClimateResilience.vue";

export default {
    data() {
        return {
            uploadInProgress: false,
            ...this.getDefaultData(),
        };
    },
    components: {
        UploadPage,
        Sidebar,
        ParamPage,
        ParamPageDD,
        SurrogatePage,
        UqPage,
        ClimateResilience,
        MeasurementsPage,
        MeasurementsPageMulti,
        UpdatePage,
        HomePage,
        InfoPage,
        ConfirmDialog,
        ThresholdExceedance,
        CompareMeasurement,
        Exploratory,
        ImageLightbox,
        VariableInversionPage,
    },
    methods: {
        getDefaultData() {
            return {
                mode: "home",
                activePage: "info",
                isLoading: false,
                completedPages: [],
                pendingMode: null,
                showConfirm: false,
                uploadPage: {
                    models: [],
                    jointCreated: false,
                },
                variablePage: {
                    data: {
                        variables: [],
                        sampleMethod: null,
                        numSamples: null,
                        randomSeed: null,
                    },
                    inputStats: {},
                    qoiTable: {},
                    nModes: 0,
                    nNodes: 0,
                    samples: [],
                    hdf5: null, // summary of the last simulation file loaded
                },
                surrogatePage: {
                    selectedLayer: null,
                    showModal: false,
                    selectedFeats: [],
                    selectedLabels: [],
                    modesList: [],
                    effectsList: [],
                    outputQoI: [],
                    splitConfig: {
                        trainTestRatio: 0.8,
                        trainTestSplit: "shuffle",
                        seed: null,
                    },
                    modelConfig: {
                        predictionType: "deterministic",
                        modelType: "",
                        gpcConfig: {
                            initConfig: {
                                p: 3,
                            },
                            trainConfig: {},
                        },
                        gbtConfig: {
                            trainConfig: {
                                maxDepth: 3,
                                numOfIter: 150,
                            },
                        },
                        nnConfig: {
                            initConfig: {
                                layers: [
                                    {
                                        id: "_init1",
                                        numOfNeurons: 128,
                                        activationFunction: "relu",
                                        dropout: 0.0,
                                    },
                                    {
                                        id: "_init2",
                                        numOfNeurons: 128,
                                        activationFunction: "relu",
                                        dropout: 0.0,
                                    },
                                    {
                                        id: "_init3",
                                        numOfNeurons: 64,
                                        activationFunction: "relu",
                                        dropout: 0.0,
                                    },
                                ],
                                outputAF: "none",
                            },
                            // Training stops early on the validation loss.
                            trainConfig: {
                                optimizer: "adam",
                                loss: "mse",
                                max_epoch: 100,
                                batch_size: 64,
                                max_patience: 20,
                                lr: 0.001,
                                weight_decay: 0.000001,
                            },
                        },
                        // Optional k-fold cross-validation of gPCE / GBT / LinReg; empty = none.
                        kFold: "",
                        tabpfnConfig: {
                            nEstimators: 8,
                            kFold: 3,
                        },
                        mdnConfig: {
                            initConfig: {
                                numComponents: 5,
                            },
                        },
                        crpsConfig: {
                            trainConfig: {
                                numSamplers: 30,
                            },
                        },
                        mosaicConfig: {
                            resolution: 0.6,
                            maxDoaFrequencies: 4,
                            maxDoaEigenvectors: 5,
                            svcConfig: {
                                C: 1.0,
                                kernel: "rbf",
                                degree: 3,
                                gamma: "scale",
                            },
                        },
                    },
                    trainResult: "",
                    // Type of the model being trained / currently trained (or uploaded),
                    // independent of the editable modelConfig dropdowns.
                    trainingModelType: "",
                    trainedModelType: "",
                    overallTrainMetrics: {},
                    individualTrainMetrics: {},
                    selectedQoIForMetric: null,
                    mosaicSubdomains: [],
                    mosaicMode: 1,
                    mosaicPlots: {
                        spaceDivision: null,
                        referenceEigenvectors: null,
                        referenceCorrelation: null,
                    },
                    mosaicModalValidation: null,
                },
                uqPage: {
                    mode: "global",
                    maxOrder: 1,
                    mean: [],
                    variance: [],
                    sensitivities: {
                        partialVariance: {},
                        sobolIndex: {},
                    },
                    shap: {},
                    prediction: [],
                    paramValues: [],
                    selectedQoI: null,
                },
                subtractPage: {
                    // Monitoring files: { columns, rows, timeIndex } summaries and file names.
                    input: null,
                    output: null,
                    inputFile: null,
                    outputFile: null,
                    // Columns of the trained/loaded model (the training features and labels).
                    modelInputs: [],
                    modelOutputs: [],
                    selectedFeatures: [],
                    plotOutputs: [],
                    // Remained effects over time: reference quantile band and warning width.
                    bandLow: 0.01,
                    bandHigh: 0.99,
                    ratio: 0.2,
                    threshold: 0.1,
                    plot: null,
                    alertPlot: null,
                    alert: null,
                    problematicRows: null,
                    problematicCount: null,
                    errorRatio: null,
                    referenceStats: null,
                    monitoringStats: null,
                },
                variableInversionPage: {
                    selectedRow: 0, // measurement row to invert
                    nSamples: 2000,
                    plot: null,
                    stats: null,
                    warning: null,
                },
                measurementsPage: {
                    zmean: null,
                    sigma: null,
                    multiModel: {},
                    done: false,
                },
                updatePage: {
                    data: {
                        nwalkers: 32,
                        nburn: 50,
                        niter: 150,
                        podReduction: false, // reduce the QoIs with POD before the update
                        podEnergy: 0.98,
                    },
                    pod: null, // { nQoi, nReduced, energy, retained, errorSource } of the last reduced update
                    mcmcPlot: null,
                    multiPlots: [],
                    mean: null,
                    variance: null,
                    mcmcAnimation: null, // object URL of the MP4; the server re-sends it after a reload
                    mcmcAnimationPending: false,
                    mcmcAnimationError: null,
                    mcmcProgress: null, // { phase, step, total, fraction } while an update runs
                },
                climateResiliencePage: {
                    longitude: 11.2499,
                    latitude: 43.7874,
                    city: null,
                    country: null,
                    experiment: null,
                    variable: null,
                    output: null,
                    models: [],
                },
            };
        },
        changeMode(mode) {
            this.pendingMode = mode;
            if (this.mode === "home") {
                this.mode = mode;
                socket.emit("mode", mode);
                this.changePage("info");
            } else if (this.mode === mode) {
                this.changePage("info");
            } else {
                this.showConfirm = true;
            }
        },
        confirmChangeMode() {
            const pendingMode = this.pendingMode;
            this.showConfirm = false;
            socket.emit("clear_session");
            this.setMcmcAnimation(null);
            Object.assign(this.$data, this.getDefaultData());
            this.mode = pendingMode;
            socket.emit("mode", this.mode);
            this.changePage("info");
        },
        cancelChangeMode() {
            this.showConfirm = false;
        },
        saveUiState() {
            // A tab with no progress mustn't replace the session another tab left behind.
            if (this.mode === "home") return;
            const { isLoading, showConfirm, pendingMode, uploadInProgress, ...state } = this.$data;
            const save = (state) => {
                const entry = JSON.stringify({ sessionId: this._sessionId, state });
                // sessionStorage covers a reload even if another tab overwrites localStorage meanwhile.
                sessionStorage.setItem("ui_state", entry);
                localStorage.setItem("ui_state", entry);
            };
            try {
                // Samples are replayed by the server and are the likeliest thing to exceed the storage quota.
                save({
                    ...state,
                    variablePage: { ...state.variablePage, samples: [] },
                    // Object URLs die with the page; the server replays the video on restore.
                    updatePage: { ...state.updatePage, mcmcAnimation: null, mcmcAnimationPending: false, mcmcProgress: null },
                });
            } catch {
                const { mode, activePage, completedPages } = state;
                save({ mode, activePage, completedPages });
            }
            localStorage.setItem("session_token", sessionStorage.getItem("session_token"));
        },
        addPageDone(page) {
            if (this.completedPages.includes(page)) return;
            this.completedPages.push(page);
        },
        changePage(page) {
            this.activePage = page;
            new Promise(resolve => setTimeout(resolve, 100)).then(() => {
                window.scrollTo(0, 0);
            });
        },
        setLoading(value) {
            this.isLoading = value;
        },
        setMcmcAnimation(data) {
            if (this.updatePage.mcmcAnimation) URL.revokeObjectURL(this.updatePage.mcmcAnimation);
            this.updatePage.mcmcAnimation = data ? URL.createObjectURL(new Blob([data], { type: "video/mp4" })) : null;
        },
        generateId() {
            return "_" + Math.random().toString(36).slice(2, 9);
        },
        convertToBase64(data) {
            return new Promise((resolve, reject) => {
                if (data instanceof Blob || data instanceof ArrayBuffer) {
                    const reader = new FileReader();
                    reader.onload = () => {
                        const base64Image = `data:image/png;base64,${reader.result.split(",")[1]}`;
                        resolve(base64Image);
                    };
                    reader.onerror = () => {
                        reject("Error reading data");
                    };
                    reader.readAsDataURL(new Blob([data]));
                } else {
                    reject("Unexpected data format received");
                }
            });
        },
        setImageFromPayload(targetSetter, data) {
            this.convertToBase64(data)
                .then((base64Image) => {
                    targetSetter(base64Image);
                    this.setLoading(false);
                })
                .catch((err) => console.error(err));
        },
        sendInChunks(file, eventName, socket, args = {}) {
            if (this.uploadInProgress) return;
            this.uploadInProgress = true;
            try {
                if (!file) return;
                if (file.size > 10 * 1024 * 1024) {
                    console.log("File size exceeds 10 MB.");
                }

                const chunkSize = 640 * 1024; // 640 KB
                let offset = 0;
                const fileName = file.name;
                const fileType = file.type;
                const self = this;

                function readChunk() {
                    const slice = file.slice(offset, offset + chunkSize);
                    const reader = new FileReader();

                    reader.onload = (e) => {
                        const chunk = e.target.result;
                        const isLast = offset + chunk.byteLength >= file.size;
                        socket.emit(eventName, {
                            name: fileName,
                            type: fileType,
                            data: chunk,
                            offset: offset,
                            total: file.size,
                            isLast: isLast,
                            ...args,
                        });

                        offset += chunk.byteLength;

                        if (!isLast) {
                            readChunk();
                        } else {
                            self.uploadInProgress = false;
                        }
                    };
                    reader.onerror = (err) => {
                        console.error("File read error:", err);
                    };
                    reader.readAsArrayBuffer(slice);
                }
                readChunk();
            } catch (error) {
                console.error(error);
                self.uploadInProgress = false;
            }
        },
    },
    mounted() {
        socket.on("connect_error", (err) => {
            console.error("Connection error:", err.message);
        });
        socket.on("connect", () => {
            console.log("Connected to server");
        });
        window.addEventListener("pagehide", this.saveUiState);
        // Arrives before the server replays its data, which then updates this state.
        // If the server no longer has the session, the saved state would point at data that's gone.
        socket.on("session", ({ id, restored }) => {
            this._sessionId = id;
            let saved = null;
            for (const store of [sessionStorage, localStorage]) {
                const entry = JSON.parse(store.getItem("ui_state"));
                if (entry?.sessionId !== id) continue;
                saved ??= entry.state;
                // A later reconnect on the open page mustn't re-apply this older state.
                store.removeItem("ui_state");
            }
            // Over the defaults, so settings added since the state was saved still exist.
            if (restored && saved) {
                const merged = deepMerge(this.getDefaultData(), saved);
                for (const key of Object.keys(saved)) this.$data[key] = merged[key];
            }
        });
        socket.on("error", (data) => {
            console.log("error: ", data);
            // A chunked upload that fails validation can emit the same error
            // once per chunk; collapse rapid duplicates so we don't stack alerts.
            const now = Date.now();
            if (data === this._lastError && now - (this._lastErrorAt || 0) < 3000) {
                this.setLoading(false);
                return;
            }
            this._lastError = data;
            this._lastErrorAt = now;
            alert("Server error: " + data);
            this.setLoading(false);
        });
        socket.on("mode", (data) => {
            this.mode = data;
        });
        function deepMerge(target, source) {
            for (const key in source) {
                if (source[key] && typeof source[key] === "object" && !Array.isArray(source[key])) {
                    if (!target[key]) target[key] = {};
                    deepMerge(target[key], source[key]);
                } else {
                    target[key] = source[key];
                }
            }
            return target;
        }
        socket.on("load_model", (data) => {
            const { variables, modelConfig } = data;
            this.variablePage.data.variables = Array.isArray(variables) ? variables : [];
            for (let variable of this.variablePage.data.variables) {
                variable["id"] = this.generateId();
            }
            this.surrogatePage.modelConfig = deepMerge(this.surrogatePage.modelConfig, modelConfig);
            this.surrogatePage.trainedModelType = modelConfig?.modelType ?? "";
            this.addPageDone("variables");
            this.addPageDone("sample");
            this.addPageDone("surrogate");
            this.addPageDone("upload");
        });
        socket.on("variables", (data) => {
            // The variable editor finds variables by id; the server doesn't send one.
            this.variablePage.data.variables = data.map((v) => ({ id: this.generateId(), ...v }));
        });
        socket.on("hdf5_loaded", (data) => {
            this.variablePage.hdf5 = data;
            this.addPageDone("variables");
            if (this.mode !== "subtracting") this.addPageDone("sample");
        });
        // A separate upload replaces part of what the simulation file loaded.
        for (const event of ["features_loaded", "labels_loaded"]) {
            socket.on(event, () => {
                this.variablePage.hdf5 = null;
            });
        }
        socket.on("sample", (data) => {
            this.variablePage.samples = data;
        });
        socket.on("shift_scale", (data) => {
            this.variablePage.data.variables = data;
        });
        socket.on("qoi", (data) => {
            const parsed = JSON.parse(data);
            this.variablePage.qoiTable = parsed;
        });
        socket.on("modes_and_nodes", ({ nModes, nNodes }) => {
            this.variablePage.nModes = nModes;
            this.variablePage.nNodes = nNodes;
        });
        socket.on("features_stats", (data) => {
            const parsed = JSON.parse(data);
            this.variablePage.inputStats = parsed;
        });
        socket.on("train_result", (data) => {
            this.surrogatePage.trainResult = data;
            if (data === "Done") {
                this.surrogatePage.trainedModelType = this.surrogatePage.trainingModelType;
            }
        });
        socket.on("train_metrics", (data) => {
            this.surrogatePage.overallTrainMetrics = data["overall"];
            this.surrogatePage.individualTrainMetrics = data["individual"];
        });
        socket.on("outputQoi", (data) => {
            this.surrogatePage.outputQoI = data;
        });
        // A newly trained or loaded model invalidates the previous inversion result.
        socket.on("inverse_posterior_cleared", () => {
            Object.assign(this.variableInversionPage, { plot: null, stats: null, warning: null });
            this.completedPages = this.completedPages.filter((p) => p !== "inversion");
        });
        socket.on("mosaic_subdomains", (data) => {
            this.surrogatePage.mosaicSubdomains = data;
        });
        socket.on("mosaic_space_division_plot", (data) => {
            this.setImageFromPayload((img) => { this.surrogatePage.mosaicPlots.spaceDivision = img; }, data);
        });
        socket.on("mosaic_reference_eigenvectors_plot", (data) => {
            this.setImageFromPayload((img) => { this.surrogatePage.mosaicPlots.referenceEigenvectors = img; }, data);
        });
        socket.on("mosaic_modal_validation_plot", (data) => {
            this.setImageFromPayload((img) => { this.surrogatePage.mosaicModalValidation = img; }, data);
        });
        socket.on("mosaic_reference_correlation_plot", (data) => {
            this.setImageFromPayload((img) => { this.surrogatePage.mosaicPlots.referenceCorrelation = img; }, data);
        });
        socket.on("mean_var", (data) => {
            const { mean, variance } = data;
            this.uqPage.mean = mean;
            this.uqPage.variance = variance;
            this.setLoading(false);
        });
        socket.on("sobol", (data) => {
            const { partialVariance, sobolIndex } = data;
            this.uqPage.sensitivities.partialVariance = partialVariance;
            this.uqPage.sensitivities.sobolIndex = sobolIndex;
            this.setLoading(false);
        });
        socket.on("sobol_plot", (data) => {
            this.setImageFromPayload((img) => { this.uqPage.sobolPlot = img; }, data);
        });
        socket.on("sobol_plot_single", (data) => {
            this.setImageFromPayload((img) => { this.uqPage.sobolPlotSingle = img; }, data);
        });
        socket.on("shap", (data) => {
            this.uqPage.shap = data;
            this.setLoading(false);
        });
        socket.on("beeswarm_plot", (data) => {
            this.setImageFromPayload((img) => { this.uqPage.beeswarmPlot = img; }, data);
        });
        socket.on("shap_plot_single", (data) => {
            this.setImageFromPayload((img) => { this.uqPage.shapPlotSingle = img; }, data);
        });
        socket.on("shap_plot_multi", (data) => {
            this.setImageFromPayload((img) => { this.uqPage.shapPlotMulti = img; }, data);
        });
        socket.on("predict", (data) => {
            this.uqPage.prediction = data[0];
            this.setLoading(false);
        });
        socket.on("save_model", (data) => {
            const blob = new Blob([data], { type: "application/octet-stream" });
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            if (this.mode === "subtracting") {
                link.download = "model.ddpm";
            }
            if (this.mode === "surrogate") {
                link.download = "model.sm";
            }
            if (this.mode === "mosaic") {
                link.download = "model.msic";
            }
            if (this.mode === "inverse") {
                link.download = "model.inv";
            }
            link.click();
            URL.revokeObjectURL(url);
        });
        socket.on("zmean", (data) => {
            this.measurementsPage.zmean = data;
            // Variable Inversion needs no measurement-error sigma.
            if (this.measurementsPage.sigma || this.mode === "inverse") {
                this.addPageDone("measurements");
            }
        });
        socket.on("multi_measurements", (data) => {
            this.measurementsPage.multiModel = data;
            const models = Object.keys(this.uploadPage.models);
            let done = false;
            for (const model of models) {
                if (
                    this.measurementsPage.multiModel[model] &&
                    Object.keys(this.measurementsPage.multiModel[model].zmean).length > 0 &&
                    Object.keys(this.measurementsPage.multiModel[model].sigma).length > 0
                ) {
                    done = true;
                } else {
                    done = false;
                }
            }
            if (done) {
                this.addPageDone("measurements");
                this.measurementsPage.done = true;
            }
        });
        socket.on("sigma", (data) => {
            this.measurementsPage.sigma = data;
            if (this.measurementsPage.zmean) {
                this.addPageDone("measurements");
            }
        });
        socket.on("update", (data) => {
            this.convertToBase64(data["mcmc"])
                .then((img) => {
                    this.updatePage.mcmcPlot = img;
                })
                .catch((err) => console.error(err));
            this.updatePage.mean = data["mean"];
            this.updatePage.variance = data["variance"];
            this.updatePage.map = data["map"];
            this.updatePage.pod = data["pod"] ?? null;
            this.updatePage.mcmcProgress = null;
            this.setLoading(false);
            // The server renders the walk animation right after this event.
            this.setMcmcAnimation(null);
            this.updatePage.mcmcAnimationPending = true;
            this.updatePage.mcmcAnimationError = null;
        });
        socket.on("mcmc_progress", (data) => {
            this.updatePage.mcmcProgress = data;
        });
        socket.on("mcmc_animation", (data) => {
            this.setMcmcAnimation(data);
            this.updatePage.mcmcAnimationPending = false;
            this.updatePage.mcmcAnimationError = null;
        });
        socket.on("mcmc_animation_error", (message) => {
            this.updatePage.mcmcAnimationPending = false;
            this.updatePage.mcmcAnimationError = message;
        });
        socket.on("update_multi", (data) => {
            const promises = data.map((plot) => this.convertToBase64(plot));
            Promise.all(promises)
                .then((base64Images) => {
                    this.updatePage.multiPlots = base64Images;
                })
                .catch((err) => {
                    console.error(err);
                });
            this.setLoading(false);
        });
        socket.on("model_io", ({ inputs, outputs }) => {
            const page = this.subtractPage;
            page.modelInputs = inputs;
            page.modelOutputs = outputs;
            // Keep a selection that still fits the model; otherwise start from all
            // features and the first six outputs (the plot's default).
            const features = (page.selectedFeatures || []).filter((f) => inputs.includes(f));
            page.selectedFeatures = features.length ? features : [...inputs];
            const shown = (page.plotOutputs || []).filter((o) => outputs.includes(o));
            page.plotOutputs = shown.length ? shown : outputs.slice(0, 6);
        });
        socket.on("subtract_input", (data) => {
            this.subtractPage.input = data;
        });
        socket.on("subtract_output", (data) => {
            this.subtractPage.output = data;
        });
        socket.on("monitoring_input_loaded", ({ filename }) => {
            this.subtractPage.inputFile = filename;
        });
        socket.on("monitoring_output_loaded", ({ filename }) => {
            this.subtractPage.outputFile = filename;
        });
        socket.on("subtract_data", (data) => {
            this.setLoading(false);
            this.setImageFromPayload((img) => { this.subtractPage.plot = img; }, data["fig"]);
            this.setImageFromPayload((img) => { this.subtractPage.alertPlot = img; }, data["alert_fig"]);
            this.subtractPage.alert = data["alert"];
            this.subtractPage.errorRatio = data["error_ratio"];
            this.subtractPage.problematicRows = data["problematic_rows"];
            this.subtractPage.problematicCount = data["problematic_count"];
            this.subtractPage.referenceStats = data["reference_statistics"];
            this.subtractPage.monitoringStats = data["monitoring_statistics"];
        });
        socket.on("models", (data) => {
            this.uploadPage.models = data;
        });
        socket.on("joint_created", () => {
            this.addPageDone("upload");
            this.uploadPage.jointCreated = true;
        });
    }
};
</script>

<style scoped>
.app-container {
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.main-content {
    margin-left: var(--sidebar-width);
    margin-top: var(--header-height);
    padding: var(--spacing-lg);
    flex-grow: 1;
    background-color: var(--bg-main);
    min-height: calc(100vh - var(--header-height) - 150px); /* Adjust for footer */
}

.loading {
    cursor: wait;
    opacity: 0.7;
}

.footer {
    margin-left: var(--sidebar-width);
    padding: var(--spacing-lg);
    background: var(--bg-sidebar);
    border-top: 1px solid var(--border-color);
    font-size: 0.85rem;
    color: var(--text-muted);
    text-align: center;
}

.footer p {
    margin-bottom: 0.25rem;
}

.app-background {
    position: fixed;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    background: linear-gradient(135deg, #f5f7fa 0%, #c3cfe2 100%);
    z-index: -1;
    opacity: 0.3;
}
</style>
