<template>
    <div class="card-pro content-card mb-4 mt-4">
        <div class="d-flex align-items-center mb-4 pb-2 border-bottom">
            <i class="bi bi-database fs-4 me-2 text-primary"></i>
            <h2 class="h4 mb-0">Simulation File (HDF5) <span class="text-muted fw-normal fs-6">(optional)</span></h2>
        </div>

        <div class="row align-items-center">
            <div class="col-md-8">
                <p class="text-muted mb-0">
                    Load the variable set, the parameter samples and the QoIs from one <code>.h5</code> file
                    to fill {{ fillsText }} at once, or set them up step by step below.
                </p>
            </div>
            <div class="col-md-4 text-end">
                <InputLoader :socket="socket" @load-file="load" :fileType="'.h5,.hdf5'" :loadType="'hdf5'" />
            </div>
        </div>

        <div v-if="variablePage.hdf5" class="small text-success d-flex align-items-center mt-3">
            <i class="bi bi-check-circle-fill me-1"></i>
            Loaded: {{ variablePage.hdf5.filename }} ({{ variablePage.hdf5.nSimulations }} simulations,
            {{ variablePage.hdf5.nVariables }} variables, {{ variablePage.hdf5.nQoi }} QoIs)
        </div>
    </div>
</template>

<script>
import InputLoader from "./InputLoader.vue";

export default {
    components: { InputLoader },
    props: {
        socket: { type: Object, required: true },
        variablePage: { type: Object, required: true },
        sendInChunks: { type: Function, required: true },
        // What the file replaces in this module.
        fillsText: { type: String, default: "the Variable Definition and Sample And Upload QoI steps" },
    },
    methods: {
        load(file) {
            this.sendInChunks(file, "load_hdf5", this.socket);
        },
    },
};
</script>

<style scoped>
.content-card {
    padding: var(--spacing-lg);
}
</style>
