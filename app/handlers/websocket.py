import asyncio
import base64
import io
import json
import logging
import os
import pickle
import struct
import sys
import tempfile
import time
import uuid
import contextlib
import functools
from types import SimpleNamespace
import bimquake
import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import socketio
import torch
import tornado
from tornado.ioloop import PeriodicCallback

# Science & Engineering imports
import plotly.io as pio
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image as RLImage, Table as RLTable, TableStyle

# Installed packages
from digital_twinning import (
    DigitalTwin, JointManager, get_variableset_from_data,
    gPCE, GBT, DNN, LinReg, MOSAIC, MDN, CRPS, TabPFN,
    get_modes_and_nodes, plot_modal_validation_errors,
    PODLowRank, error_std, read_simulation_file, SimulationFileError,
    describe_QoI, filtered_QoI,
)
import dataclasses
import h5py
from digital_twinning.model_updating.mcmc_animation import animate_MCMC_walk
from digital_twinning.utils import preprocess_modeshape_data as ppm
from digital_twinning.utils.weather_effect_subtraction import plot_remained_effects_over_time
from uncertain_variables import generate_stndrn_variable_set
from uncertain_variables.variable_set import VariableSet
from uncertain_variables.variable import Variable
from uncertain_variables.distributions import NormalDistribution, UniformDistribution, LogNormalDistribution, BetaDistribution, ExponentialDistribution, TranslatedDistribution
import utils.climate_resilience as cr
import utils.climate_plotting as cp



# Local library imports
from utils.preprocess_modeshape_data import (
    plot_correlation,
    scatter_plot,
)
import utils.get_openmeteo_data as openmeteo
from handlers.rate_limiter import RateLimiter
from handlers import map_store
from handlers.safe_unpickle import restricted_loads

# Configuration
os.environ["SCIPY_ARRAY_API"] = "1"
# BASE_DIR points to the 'app' directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Torch models (DNN, MDN, CRPS) and TabPFN train and predict here: the first GPU if
# there is one, else the CPU.
COMPUTE_DEVICE = "cuda:0" if torch.cuda.is_available() else "cpu"

# Columns that hold timestamps in monitoring files (matched case-insensitively).
TIME_COLUMNS = ("datetime", "timestamp", "time", "date")


def _as_datetime(values):
    """DatetimeIndex if every value is a date/time string, else None. Numbers are
    never taken as times (pandas would read them as nanoseconds since 1970)."""
    if values.dtype != object:
        return None
    parsed = pd.to_datetime(values, errors="coerce")
    return pd.DatetimeIndex(parsed) if parsed.notna().all() else None


def read_table_csv(source, time_index=False):
    """A CSV (upload bytes or a path) as a DataFrame. A leading column without a
    header (the index pandas writes with to_csv) is not data and is dropped. With
    time_index, a timestamp index or time column becomes the DatetimeIndex (the time
    axis of the monitoring plots); otherwise rows are numbered from 0."""
    df = pd.read_csv(io.BytesIO(source) if isinstance(source, bytes) else source)
    time = None
    if len(df.columns) and str(df.columns[0]).startswith("Unnamed: 0"):
        index_col = df.pop(df.columns[0])
        time = _as_datetime(index_col) if time_index else None
    if time_index and time is None:
        for col in df.columns:
            if str(col).lower() in TIME_COLUMNS:
                time = _as_datetime(df[col])
                if time is not None:
                    df = df.drop(columns=col)
                    break
    df.index = time.rename(None) if time is not None else pd.RangeIndex(len(df))
    return df

class AppHandler(socketio.AsyncNamespace):
    def __init__(self, application, args):
        super().__init__("/")
        self.application = application
        self.args = args
        self.data = {}  # Keyed by socket ID
        self.socket_to_session = {} # Keyed by session ID
        self.last_activity = {}
        self.cleanup_callback = None
        self.rate_limiter = RateLimiter(max_requests=200, window_seconds=60)
        self.setup_cleanup_task()

    # --- Session & Lifecycle ---
    def setup_cleanup_task(self):
        if self.cleanup_callback is None:
            # 1 hour check interval (3600 * 1000 ms)
            self.cleanup_callback = PeriodicCallback(
                self.cleanup_expired_sessions, 3600 * 1000
            )
            self.cleanup_callback.start()

    async def cleanup_expired_sessions(self):
        try:
            now = time.time()
            expired_sids = [
                sid for sid, last_active in self.last_activity.items()
                if now - last_active > 172800  # 2 days
            ]

            for sid in expired_sids:
                self.data.pop(sid, None)
                self.last_activity.pop(sid, None)
                # Reverse lookup for session cleanup if needed
                session_id = next((k for k, v in self.socket_to_session.items() if v == sid), None)
                if session_id:
                    self.socket_to_session.pop(session_id)
                logging.info(f"Cleaned up expired session: {sid}")
        except Exception as e:
            logging.error(f"Error during cleanup: {e}")

    def decode_session_token(self, token):
        if token:
            try:
                decoded = tornado.web.decode_signed_value(
                    secret=self.application.settings["cookie_secret"],
                    name="session_id",
                    value=token,
                    max_age_days=3,
                )
                if decoded:
                    return decoded.decode()
            except Exception as e:
                logging.error(f"Session decoding error: {e}")
        return None

    def get_or_create_session_id(self, auth):
        auth = auth or {}
        session_id = self.decode_session_token(auth.get("session"))
        if session_id:
            return session_id
        # A new tab or browser start resumes the last session left, unless it's still open in another tab.
        last_id = self.decode_session_token(auth.get("last"))
        if last_id:
            current_sid = self.socket_to_session.get(last_id)
            if not (current_sid and self.server.manager.is_connected(current_sid, self.namespace)):
                return last_id
        return str(uuid.uuid4())

    async def on_connect(self, sid, environ, auth=None):
        logging.info(f"Client connected: {sid}")
        self.data[sid] = {}
        self.last_activity[sid] = time.time()
        session_id = self.get_or_create_session_id(auth)
        # The tab keeps this token and sends it back on reconnect; a cookie can't do this
        # because the socket's origin isn't necessarily the one serving the page.
        token = tornado.web.create_signed_value(
            self.application.settings["cookie_secret"], "session_id", session_id
        ).decode()
        restored = bool(self.data.get(self.socket_to_session.get(session_id)))
        await self.emit("session", {"id": session_id, "token": token, "restored": restored}, to=sid)
        try:
            await self.restore_client_data(sid, session_id)
        except Exception as e:
            # An exception here would make Socket.IO reject the connection, leaving the page with no socket.
            logging.error(f"Restore session error: {e}")
        self.socket_to_session[session_id] = sid

    async def on_disconnect(self, sid):
        logging.info(f"Client disconnected: {sid}")

    async def on_clear_session(self, sid):
        self.data[sid] = {}

    async def restore_client_data(self, sid, session_id):
        old_sid = self.socket_to_session.get(session_id)
        if old_sid and old_sid in self.data:
            self.data[sid] = self.data.pop(old_sid)
        else:
            self.data[sid] = {}
        
        d = self.data[sid]
        if not d: return

        # Restore stateful components
        if d.get("mode"): await self.emit("mode", d["mode"], to=sid)
        if d.get("model"): await self.send_model(sid)
        if d.get("variableset"): await self.send_variableset(sid)
        if d.get("zmean") is not None: await self.emit("zmean", d["zmean"].to_dict(), to=sid)
        if d.get("sigma") is not None: await self.emit("sigma", d["sigma"].to_dict(), to=sid)
        if d.get("subtract_input") is not None: await self.emit("subtract_input", self.monitoring_summary(d["subtract_input"]), to=sid)
        if d.get("subtract_output") is not None: await self.emit("subtract_output", self.monitoring_summary(d["subtract_output"]), to=sid)
        
        if d.get("models"):
            await self.emit("models", self.format_models(d["models"]), to=sid)
            await self.send_multi_measurements(sid)
            if d.get("joint_manager"): await self.emit("joint_created", to=sid)
        
        if d.get("building_data"): await self.emit("building_data", json.dumps(d["building_data"]), to=sid)
        if d.get("climate_fig"): await self.emit("climate_fig", d["climate_fig"], to=sid)
        if d.get("mcmc_animation"): await self.emit("mcmc_animation", d["mcmc_animation"], to=sid)
        if d.get("sample") is not None: await self.emit("sample", d["sample"].to_numpy().tolist(), to=sid)
        if d.get("qoi") is not None:
            await self.emit("qoi", d["qoi"].describe().to_json(), to=sid)
            await self.send_modes_and_nodes(sid, d["qoi"])

        if d.get("location_data"):
            module = "earthquake" if "ParaTR" in d["location_data"] else "climate"
            await self.emit("location_data", {
                "module": module,
                "city": d["location_data"]["city"],
                "country": d["location_data"]["country"]
            }, to=sid)

    # --- Utilities ---
    async def _check_rate_limit(self, sid):
        if not self.rate_limiter.is_allowed(sid):
            await self.emit("error", "Rate limit exceeded.", to=sid)
            return False
        return True

    def _render_png(self, fig):
        buf = io.BytesIO()
        if hasattr(fig, 'savefig'):
            # "tight" grows the image to fit text that overflows the figure, e.g. a long
            # title on a narrow correlation heatmap, which would otherwise be cut off.
            fig.savefig(buf, format="png", bbox_inches="tight")
        else:  # Plotly figure
            pio.write_image(fig, buf, format="png")
        buf.seek(0)
        return buf.read()

    async def fig_to_binary(self, fig):
        # Rendering is slow and CPU-bound; keep it off the event loop.
        return await asyncio.to_thread(self._render_png, fig)

    async def recieve_chunks(self, sid, data):
        name = data["name"]
        if "chunks" not in self.data[sid]: self.data[sid]["chunks"] = {}
        chunks = self.data[sid]["chunks"].setdefault(name, [])
        chunks.append(data["data"])

        if data.get("isLast"):
            complete = b"".join(chunks)
            del self.data[sid]["chunks"][name]
            return complete, name
        return None, None

    # --- Formatting ---
    def format_variables(self, variables):
        mapping = {
            "NormalDistribution": "normal",
            "UniformDistribution": "uniform",
            "LogNormalDistribution": "logNormal",
            "BetaDistribution": "beta",
            "ExponentialDistribution": "exponential",
        }
        res = []
        for name, dist in variables.items():
            shift_scale = {}
            if isinstance(dist, TranslatedDistribution):
                # e.g. from a simulation file: show the base distribution with its shift/scale.
                shift_scale = {"shift": dist.shift, "scale": dist.scale}
                dist = dist.dist
            cls = dist.__class__.__name__
            p = {"name": name, "distribution": mapping.get(cls, "unknown"), **shift_scale}
            if cls in ["NormalDistribution", "LogNormalDistribution"]:
                p.update({"distParam1": dist.mu, "distParam2": dist.sigma})
            elif cls in ["UniformDistribution", "BetaDistribution"]:
                p.update({"distParam1": dist.a, "distParam2": dist.b})
            elif cls == "ExponentialDistribution":
                p.update({"distParam1": dist.lambda_})
            res.append(p)
        return res

    def format_model_config(self, model):
        # The model class names match the UI's modelType values.
        m_type = type(model).__name__
        cfg = {"modelType": m_type}
        if m_type == "MOSAIC":
            kwargs = model.class_kwargs or {}
            cfg["mosaicConfig"] = {
                "resolution": model.resolution,
                "maxDoaFrequencies": model.max_freq_degree,
                "maxDoaEigenvectors": model.max_vect_degree,
                "svcConfig": {
                    "C": kwargs.get("C", 1.0),
                    "kernel": kwargs.get("kernel", "rbf"),
                    "degree": kwargs.get("degree", 3),
                    "gamma": kwargs.get("gamma", "scale"),
                },
            }
        elif m_type == "gPCE":
            cfg["gpcConfig"] = {"trainConfig": {}, "initConfig": {"p": model.p}}
        elif m_type == "GBT":
            params = model.model.get_params()
            cfg["gbtConfig"] = {
                "trainConfig": {"maxDepth": params.get("max_depth"), "numOfIter": params.get("n_estimators")},
            }
        elif m_type == "DNN":
            cfg["nnConfig"] = {
                "trainConfig": getattr(model, "train_config", {}),
                "initConfig": {"layers": model.layers, "outputAF": model.outputAF},
            }
        return cfg

    def format_models(self, models):
        return {name: obj["model"].Q.variable_names() for name, obj in models.items()}

    # --- Data Emitters ---
    async def send_model(self, sid):
        m = self.data[sid]["model"]
        if isinstance(m, MOSAIC):
            await self.emit("train_result", "Done", to=sid)
            await self.emit("load_model", {
                "variables": self.format_variables(m.Q.variables),
                "modelConfig": self.format_model_config(m)
            }, to=sid)
            subdomains = await asyncio.to_thread(m.get_number_of_subdomains)
            await self.emit("mosaic_subdomains", np.asarray(subdomains).astype(int).tolist(), to=sid)
            return
        sample_df, qoi_df = self.ui_frames(m)
        await self.emit("sample", sample_df.to_numpy().tolist(), to=sid)
        await self.emit("train_result", "Done", to=sid)
        await self.emit("load_model", {
            "variables": self.format_variables(m.Q.variables),
            "modelConfig": self.format_model_config(m)
        }, to=sid)
        await self.emit("qoi", qoi_df.describe().to_json(), to=sid)
        await self.emit("outputQoi", self.model_output_names(m), to=sid)
        await self.emit("features_stats", sample_df.describe().to_json(), to=sid)
        await self.send_model_io(sid)

    async def send_modes_and_nodes(self, sid, qoi_df):
        # MOSAIC QoI columns are "f.<mode>" and "S.<mode>.<node>.<dir>"; for any
        # other naming this yields (0, 0), so it's safe to send for every QoI load.
        try:
            n_modes, n_nodes = get_modes_and_nodes(qoi_df)
        except Exception as e:
            logging.warning(f"Could not infer modes/nodes from QoI columns: {e}")
            n_modes, n_nodes = 0, 0
        await self.emit("modes_and_nodes", {"nModes": int(n_modes), "nNodes": int(n_nodes)}, to=sid)

    async def send_modal_validation(self, sid, model, x_val, y_val):
        # Boxplots of the per-mode relative frequency and MAC errors on the validation split.
        try:
            def _plot():
                freq_errors, mac_errors = model.modal_validation(x_val, y_val)
                return plot_modal_validation_errors(freq_errors, mac_errors)
            fig = await asyncio.to_thread(_plot)
            await self.emit("mosaic_modal_validation_plot", await self.fig_to_binary(fig), to=sid)
        except Exception as e:
            logging.error(f"Modal validation error: {e}")
            await self.emit("error", f"Modal validation error: {e}", to=sid)

    async def send_mcmc_animation(self, sid, render):
        # `render(path)` writes the MCMC random-walk MP4 to `path` (needs ffmpeg). It runs
        # after the "update" event, so a failure here only loses the video, not the results.
        self.data[sid].pop("mcmc_animation", None)

        def _render():
            fd, path = tempfile.mkstemp(suffix=".mp4")
            os.close(fd)
            try:
                render(path)
                with open(path, "rb") as f:
                    return f.read()
            finally:
                if os.path.exists(path):
                    os.remove(path)

        try:
            video = await asyncio.to_thread(_render)
        except Exception as e:
            logging.error(f"MCMC animation error: {e}")
            await self.emit("mcmc_animation_error", str(e), to=sid)
            return
        self.data[sid]["mcmc_animation"] = video
        await self.emit("mcmc_animation", video, to=sid)

    def _track_mcmc_progress(self, sid, target, nwalkers, nburn, niter):
        # Emits "mcmc_progress" while `target` (DigitalTwin or JointManager) runs emcee, which
        # calls get_logprob once per walker per step plus once per walker for the start, so
        # calls // nwalkers is the step. Returns a function that removes the hook.
        loop = asyncio.get_running_loop()
        original = target.get_logprob
        nwalkers, nburn, niter = max(int(nwalkers), 1), int(nburn), int(niter)
        total = nburn + niter
        state = {"calls": 0, "last_step": -1, "last_emit": 0.0}

        def counted(*args, **kwargs):
            state["calls"] += 1
            step = min(max(state["calls"] - nwalkers, 0) // nwalkers, total)
            now = time.monotonic()
            if step != state["last_step"] and (now - state["last_emit"] >= 0.2 or step == total):
                state["last_step"], state["last_emit"] = step, now
                burning = step < nburn
                payload = {
                    "phase": "burn-in" if burning else "sampling",
                    "step": step if burning else step - nburn,
                    "total": nburn if burning else niter,
                    "fraction": step / total if total else 1.0,
                }
                asyncio.run_coroutine_threadsafe(self.emit("mcmc_progress", payload, to=sid), loop)
            return original(*args, **kwargs)

        target.get_logprob = counted
        return lambda: target.__dict__.pop("get_logprob", None)

    @staticmethod
    def _render_joint_animation(joint_manager, index, path):
        # JointManager has no animate method, so present model `index`'s slice of the
        # joint chain with the DigitalTwin attributes animate_MCMC_walk reads. The
        # joint sampler doesn't keep its burn-in, so only the sampling steps are shown.
        Q = joint_manager.models[index].Q
        chain = np.asarray(joint_manager.sampler.get_chain())[:, :, joint_manager.indices[index]]
        map_df = joint_manager.get_MAP_by_model(scaled=True)[index]
        walk = SimpleNamespace(
            model=SimpleNamespace(Q=Q),
            sampler=SimpleNamespace(get_chain=lambda: chain),
            burn_chain=None,
            get_MAP=lambda: map_df,
        )
        animate_MCMC_walk(walk, Q.sample(1000), filename=path, include_burn=False, map=True)

    async def send_variableset(self, sid):
        await self.emit("variables", self.format_variables(self.data[sid]["variableset"].variables), to=sid)

    async def send_multi_measurements(self, sid):
        res = {
            k: {
                "zmean": v["zmean"].to_dict() if "zmean" in v else {},
                "sigma": v["sigma"].to_dict() if "sigma" in v else {},
            } for k, v in self.data[sid]["models"].items()
        }
        await self.emit("multi_measurements", res, to=sid)

    # --- Data Loading Handlers ---
    async def on_load_features(self, sid, data):
        try:
            complete, name = await self.recieve_chunks(sid, data)
            if not complete: return

            df = await asyncio.to_thread(read_table_csv, complete)
            self.data[sid]["sample"] = df
            self.data[sid]["variableset"] = get_variableset_from_data(df)
            
            await self.emit("features_loaded", {"filename": name}, to=sid)
            await self.emit("sample", df.to_numpy().tolist(), to=sid)
            await self.emit("features_stats", df.describe().to_json(), to=sid)
            await self.send_variableset(sid)
        except Exception as e:
            logging.error(f"Load features error: {e}")
            await self.emit("error", f"Load features error: {e}", to=sid)

    async def on_load_sample(self, sid, data):
        try:
            complete, name = await self.recieve_chunks(sid, data)
            if not complete: return

            df = await asyncio.to_thread(read_table_csv, complete)
            self.data[sid]["sample"] = df
            if self.data[sid].get("variableset") is None:
                self.data[sid]["variableset"] = get_variableset_from_data(df)

            await self.emit("features_loaded", {"filename": name}, to=sid)
            await self.emit("sample", df.to_numpy().tolist(), to=sid)
            await self.emit("features_stats", df.describe().to_json(), to=sid)
        except Exception as e:
            logging.error(f"Load sample error: {e}")
            await self.emit("error", f"Load sample error: {e}", to=sid)

    # Modules whose data steps take a simulation file (Multi-infrastructure and Climate don't).
    HDF5_MODES = ("subtracting", "surrogate", "inverse", "mosaic")

    async def on_load_hdf5(self, sid, data):
        """Simulation file (digital_twinning HDF5): fills the variable set, the parameter
        samples and the QoIs in one go, replacing the separate variable/sample/QoI uploads."""
        try:
            complete, name = await self.recieve_chunks(sid, data)
            if not complete: return
            if self.data[sid].get("mode") not in self.HDF5_MODES:
                await self.emit("error", "Simulation files can't be loaded in this module.", to=sid)
                return

            def _read():
                with h5py.File(io.BytesIO(complete), "r") as f:
                    return read_simulation_file(f)
            try:
                q_df, qoi_df, Q = await asyncio.to_thread(_read)
            except SimulationFileError as e:
                await self.emit("error", f"{name} isn't a valid simulation file: " + "; ".join(e.problems), to=sid)
                return
            except OSError:
                await self.emit("error", f"{name} isn't an HDF5 file.", to=sid)
                return
            if q_df.empty:
                await self.emit("error", f"{name} has no completed simulations.", to=sid)
                return
            # The frames are indexed by simulation_id; the app works on positional rows.
            q_df, qoi_df = q_df.reset_index(drop=True), qoi_df.reset_index(drop=True)
            self.data[sid].update({"variableset": Q, "sample": q_df, "qoi": qoi_df})

            await self.send_variableset(sid)
            await self.emit("sample", q_df.to_numpy().tolist(), to=sid)
            await self.emit("features_stats", q_df.describe().to_json(), to=sid)
            await self.emit("qoi", qoi_df.describe().to_json(), to=sid)
            await self.send_modes_and_nodes(sid, qoi_df)
            await self.emit("hdf5_loaded", {
                "filename": name, "nSimulations": len(q_df),
                "nVariables": Q.num_variables(), "nQoi": qoi_df.shape[1],
            }, to=sid)
        except Exception as e:
            logging.error(f"Load HDF5 error: {e}")
            await self.emit("error", f"Load simulation file error: {e}", to=sid)

    async def on_sample(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            variableset = self.data[sid].get("variableset")
            if variableset is None:
                await self.emit("error", "Please define variables before sampling.", to=sid)
                return

            n = int(data["numSamples"])
            method = data.get("sampleMethod") or "MC"
            seed = data.get("randomSeed")
            seed = int(seed) if seed is not None and seed != "" else None

            arr = await asyncio.to_thread(
                variableset.sample, n, method=method, random_seed=seed
            )
            df = pd.DataFrame(np.asarray(arr), columns=variableset.variable_names())
            self.data[sid]["sample"] = df

            await self.emit("sample", df.to_numpy().tolist(), to=sid)
            await self.emit("features_stats", df.describe().to_json(), to=sid)
        except Exception as e:
            logging.error(f"Sampling error: {e}")
            await self.emit("error", f"Sampling error: {e}", to=sid)

    # An inverse MDN/CRPS (Direct Inversion) maps measured responses (its QoI_names) to
    # parameters (its Q), so Q/QoI_names name its outputs/inputs, the reverse of every
    # other model. These helpers give the model's actual input and output columns.
    @staticmethod
    def is_inverse_model(model):
        return isinstance(model, (MDN, CRPS)) and bool(getattr(model, "inverse", False))

    @staticmethod
    def model_input_names(model):
        names = getattr(model, "input_names", None)
        return list(names) if names is not None else list(model.Q.variable_names())

    @staticmethod
    def model_output_names(model):
        names = getattr(model, "output_names", None)
        return list(names) if names is not None else list(model.QoI_names)

    def ui_frames(self, model):
        """(features, labels) as the UI shows them: parameters and QoIs. An inverse
        model stores its inputs (QoIs) in `samples` and its outputs (parameters) in `QoI`."""
        if self.is_inverse_model(model):
            return model.QoI, model.samples
        return model.samples, model.QoI

    def prior_variableset(self, sid, names):
        """The user-defined VariableSet restricted to `names`; a parameter missing from
        it (e.g. an uploaded sample column) gets a distribution fitted to its data."""
        defined = getattr(self.data[sid].get("variableset"), "variables", {}) or {}
        q_set = VariableSet()
        for name in names:
            dist = defined.get(name)
            if dist is None:
                dist = get_variableset_from_data(self.data[sid]["sample"][[name]]).variables[name]
            q_set.add(Variable(name, dist))
        return q_set

    @classmethod
    def evaluate_probabilistic(cls, model, y_train, x_val, y_val, device=COMPUTE_DEVICE):
        # Upstream MDN.evaluate_model refuses inverse models, but its point metrics
        # (_evaluate_model, via predict) don't depend on the direction.
        if cls.is_inverse_model(model) and isinstance(model, MDN):
            ind, over = model._evaluate_model(y_train, x_val, y_val)
        else:
            ind, over = model.evaluate_model(y_train, x_val, y_val, device=device)
        # _evaluate_model names a single output after QoI_names[0], a model input when inverse.
        outputs = cls.model_output_names(model)
        if len(ind.index) == len(outputs):
            ind.index = outputs
        return ind, over

    @classmethod
    def ensure_dataframes(cls, model):
        """The app works on DataFrames; a model trained from plain arrays stores arrays."""
        if not isinstance(model.samples, pd.DataFrame):
            model.samples = pd.DataFrame(model.samples, columns=cls.model_input_names(model))
        if not isinstance(model.QoI, pd.DataFrame):
            model.QoI = pd.DataFrame(model.QoI, columns=cls.model_output_names(model))

    async def on_load_model(self, sid, data):
        try:
            complete, name = await self.recieve_chunks(sid, data)
            if not complete: return

            model = await asyncio.to_thread(restricted_loads, complete)
            if self.is_inverse_model(model) and self.data[sid].get("mode") != "inverse":
                await self.emit("error", "This model was trained for Direct Inversion (measured "
                                "responses -> parameters); load it in the Direct Inversion module.", to=sid)
                return
            self.ensure_dataframes(model)
            # A loaded model has no split from this session; drop any left over from earlier training.
            self.data[sid].pop("train_val_split", None)
            self.data[sid].pop("inverse_posterior", None)
            await self.emit("inverse_posterior_cleared", to=sid)
            # samples/QoI hold the features/labels selected when the model was trained.
            sample_df, qoi_df = self.ui_frames(model)
            self.data[sid].update({
                "model": model, "variableset": model.Q,
                "sample": sample_df, "qoi": qoi_df,
                "selected_sample": sample_df, "selected_qoi": qoi_df,
            })
            await self.send_model(sid)
        except Exception as e:
            logging.error(f"Load model error: {e}")
            await self.emit("error", f"Load model error: {e}", to=sid)

    async def _load_csv_chunk(self, sid, data, *, store_key, loaded_event, data_event, formatter, error_label,
                              reader=lambda raw: pd.read_csv(io.BytesIO(raw))):
        try:
            complete, name = await self.recieve_chunks(sid, data)
            if not complete: return
            df = await asyncio.to_thread(reader, complete)
            self.data[sid][store_key] = df
            await self.emit(loaded_event, {"filename": name}, to=sid)
            await self.emit(data_event, formatter(df), to=sid)
        except Exception as e:
            await self.emit("error", f"{error_label}: {e}", to=sid)

    async def on_qoi_csv(self, sid, data):
        await self._load_csv_chunk(sid, data, store_key="qoi", loaded_event="labels_loaded",
                                    data_event="qoi", formatter=lambda df: df.describe().to_json(),
                                    error_label="Load QoI error", reader=read_table_csv)
        if self.data[sid].get("qoi") is not None:
            await self.send_modes_and_nodes(sid, self.data[sid]["qoi"])

    async def on_qoi_unv(self, sid, data):
        # Consume the upload first so the buffered chunks are always drained and
        # any validation error is emitted once (on the final chunk) rather than
        # once per chunk.
        retrieved_file, filename = await self.recieve_chunks(sid, data)
        if retrieved_file is None:
            return
        if "weather_full" not in self.data[sid]:
            await self.emit(
                "error",
                "A .unv QoI file needs weather data first: use the Input Features "
                "loader to fetch weather from the API (or upload a plain .csv QoI "
                "file instead).",
                to=sid,
            )
            return
        if self.data[sid].get("sample") is None:
            await self.emit("error", "Please load the input features before the QoI file.", to=sid)
            return
        temp_path = None
        try:
            fd, temp_path = tempfile.mkstemp(suffix=".unv")
            with os.fdopen(fd, 'wb') as tmp:
                tmp.write(retrieved_file)

            def _process_unv(path, weather_full, x_cols):
                df = ppm.df_from_unv(path)
                modeshapes_df = ppm.merge_dataframes(df, weather_full)
                modes = sorted(df['mode_id'].unique().tolist())
                modeshapes_dict = ppm.separate__and_flip_modes(modeshapes_df)
                modeshapes_df = ppm.merge_modes(modeshapes_dict)

                # Only prune constant *target* columns (frequency/modeshapes) -
                # weather predictor columns must survive even if constant over this window.
                protected_cols = [c for c in modeshapes_df.columns if c in x_cols or c in ('Datetime', 'mode_id')]
                reduced = ppm.remove_constant_columns(modeshapes_df.drop(columns=protected_cols))
                modeshapes_df = pd.concat([modeshapes_df[protected_cols], reduced], axis=1)

                # select_cols builds a UniformDistribution(min, max) per x_col, which
                # requires min != max - drop weather columns that are constant over
                # this UNV's time window since they carry no information anyway.
                x_cols = [c for c in x_cols if modeshapes_df[c].min() != modeshapes_df[c].max()]

                y_cols = 'frequency+modeshapes'
                X, y, _, _ = ppm.select_cols(modeshapes_df, modes, x_cols, y_cols)
                mask = y.notna().all(axis=1)
                y = y[mask]
                X = X.loc[mask]
                return X, y

            X, y = await asyncio.to_thread(
                _process_unv,
                temp_path,
                self.data[sid]["weather_full"],
                self.data[sid]["sample"].columns.tolist(),
            )
            if X.shape[1] == 0:
                await self.emit(
                    "error",
                    "All weather predictors were constant over this UNV file's "
                    "time window (recording session shorter than the weather "
                    "data's resolution) and were dropped - no usable features "
                    "remain. Fetch weather data at a finer resolution or use a "
                    "longer UNV recording.",
                    to=sid,
                )
                return

            self.data[sid]["sample"] = X
            self.data[sid]["qoi"] = y
            await self.emit(
                "qoi", self.data[sid]["qoi"].describe().to_json(), to=sid
            )
            await self.send_modes_and_nodes(sid, self.data[sid]["qoi"])
            await self.emit("labels_loaded", {"filename": filename}, to=sid)
        except Exception as e:
            await self.emit("error", f"Error handling event load_unv: {str(e)}", to=sid)
        finally:
            if temp_path and os.path.exists(temp_path):
                os.remove(temp_path)

    async def on_load_zmean(self, sid, data):
        await self._load_csv_chunk(sid, data, store_key="zmean", loaded_event="zmean_loaded",
                                    data_event="zmean", formatter=lambda df: df.to_dict(),
                                    error_label="Load Z-mean error")

    async def on_load_sigma(self, sid, data):
        await self._load_csv_chunk(sid, data, store_key="sigma", loaded_event="sigma_loaded",
                                    data_event="sigma", formatter=lambda df: df.to_dict(),
                                    error_label="Load Sigma error")

    # --- Weather Effect Modeling: monitoring data and effect removal ---
    @staticmethod
    def monitoring_summary(df):
        """What the client needs of a monitoring file: its columns (to compare with
        the model's inputs/outputs), the row count and whether it has a time axis."""
        return {
            "columns": [str(c) for c in df.columns],
            "rows": int(len(df)),
            "timeIndex": isinstance(df.index, pd.DatetimeIndex),
        }

    async def send_model_io(self, sid):
        """The current model's input and output columns: the monitoring data must have them."""
        model = self.data[sid].get("model")
        if model is None or isinstance(model, MOSAIC):
            return
        await self.emit("model_io", {
            "inputs": self.model_input_names(model),
            "outputs": self.model_output_names(model),
        }, to=sid)

    async def on_load_subtract_input(self, sid, data):
        await self._load_csv_chunk(sid, data, store_key="subtract_input", loaded_event="monitoring_input_loaded",
                                    data_event="subtract_input", formatter=self.monitoring_summary,
                                    error_label="Load monitoring input error",
                                    reader=lambda raw: read_table_csv(raw, time_index=True))

    async def on_load_subtract_output(self, sid, data):
        await self._load_csv_chunk(sid, data, store_key="subtract_output", loaded_event="monitoring_output_loaded",
                                    data_event="subtract_output", formatter=self.monitoring_summary,
                                    error_label="Load monitoring output error",
                                    reader=lambda raw: read_table_csv(raw, time_index=True))

    @staticmethod
    def json_records(df, limit=None):
        """DataFrame rows as JSON-safe records (NaN/inf -> None), at most `limit` rows."""
        df = (df if limit is None else df.head(limit)).copy()
        for col in df.columns:
            if pd.api.types.is_datetime64_any_dtype(df[col]):
                df[col] = df[col].astype(str)       # timestamps aren't JSON
        df = df.replace([np.inf, -np.inf], np.nan)
        return df.astype(object).where(df.notna(), None).to_dict(orient="records")

    async def on_threshold_exceed(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid].get("model")
            if model is None:
                await self.emit("error", "Train or load a model first.", to=sid)
                return
            q_mon = self.data[sid].get("subtract_input")
            y_mon = self.data[sid].get("subtract_output")
            if q_mon is None or y_mon is None:
                await self.emit("error", "Upload both the monitoring input and output first.", to=sid)
                return

            inputs, outputs = self.model_input_names(model), self.model_output_names(model)
            missing_in = [c for c in inputs if c not in q_mon.columns]
            missing_out = [c for c in outputs if c not in y_mon.columns]
            if missing_in or missing_out:
                parts = []
                if missing_in:
                    parts.append(f"input column(s) {missing_in}")
                if missing_out:
                    parts.append(f"output column(s) {missing_out}")
                await self.emit("error", "The monitoring data lack the model's " + " and ".join(parts) + ".", to=sid)
                return
            if len(q_mon) != len(y_mon):
                await self.emit("error", f"The monitoring input has {len(q_mon)} rows and the output "
                                         f"{len(y_mon)}; they must describe the same measurements.", to=sid)
                return
            # Model column order; extra columns are not used.
            q_mon, y_mon = q_mon[inputs], y_mon[outputs]
            if not isinstance(y_mon.index, pd.DatetimeIndex) and isinstance(q_mon.index, pd.DatetimeIndex):
                y_mon = y_mon.set_axis(q_mon.index)     # the time axis may come from either file
            q_mon = q_mon.set_axis(y_mon.index)

            selected = [f for f in data.get("selected_features") or [] if f in inputs]
            if not selected:
                await self.emit("error", "Select at least one feature whose effect is removed.", to=sid)
                return
            band = tuple(float(b) for b in data.get("band") or (0.01, 0.99))
            if len(band) != 2 or not 0 <= band[0] < band[1] <= 1:
                await self.emit("error", "The reference band needs two quantiles with 0 ≤ lower < upper ≤ 1.", to=sid)
                return
            ratio = float(data.get("ratio", 0.05))
            threshold = float(data.get("threshold", 0.1))
            plot_outputs = [o for o in data.get("outputs") or [] if o in outputs] or None   # None: first 6

            # Healthy reference: the training split. A loaded model has no split from this
            # session; its stored training data are used instead.
            split = self.data[sid].get("train_val_split")
            x_ref, y_ref = (split["x_train"], split["y_train"]) if split else self.ui_frames(model)
            x_ref, y_ref = x_ref[inputs], y_ref[outputs]
            # Probabilistic models map in the predicted distributions; they run on the compute device.
            options = {"device": COMPUTE_DEVICE} if isinstance(model, (MDN, CRPS, TabPFN)) else {}

            remained_ref = await model.subtract_effects(x_ref, y_ref, selected, silent=True, **options)
            (
                alert_fig, alert, remained_mon, error_ratio,
                problematic_rows, reference_statistics, monitoring_statistics,
            ) = await model.plot_subtract_effects_and_alert(
                x_ref, y_ref, q_mon, y_mon, selected, threshold_ratio=threshold, silent=True, **options,
            )
            time_fig = await asyncio.to_thread(
                plot_remained_effects_over_time, remained_ref, remained_mon,
                outputs=plot_outputs, band=band, ratio=ratio,
            )

            self.data[sid]["remained_effects"] = remained_mon
            self.data[sid]["reference_statistics"] = reference_statistics
            self.data[sid]["monitoring_statistics"] = monitoring_statistics
            row_limit = 500
            await self.emit(
                "subtract_data",
                {
                    "fig": await self.fig_to_binary(time_fig),
                    "alert_fig": await self.fig_to_binary(alert_fig),
                    "alert": bool(alert),
                    "error_ratio": float(error_ratio),
                    "problematic_rows": self.json_records(problematic_rows.reset_index(), limit=row_limit),
                    "problematic_count": int(len(problematic_rows)),
                    "reference_statistics": self.json_records(reference_statistics.reset_index()),
                    "monitoring_statistics": self.json_records(monitoring_statistics.reset_index()),
                },
                to=sid,
            )
        except Exception as e:
            logging.error(f"Threshold exceedance error: {e}")
            await self.emit("error", f"Effect removal error: {e}", to=sid)

    async def on_save_subtracted_data(self, sid):
        await self.emit(
            "subtracted_data",
            self.data[sid]["remained_effects"].to_csv(index=False),
            to=sid,
        )

    async def on_save_reference_stats(self, sid):
        await self.emit(
            "reference_stats",
            self.data[sid]["reference_statistics"].to_csv(index=False),
            to=sid
        )

    async def on_save_monitoring_stats(self, sid):
        await self.emit(
            "monitoring_stats",
            self.data[sid]["monitoring_statistics"].to_csv(index=False),
            to=sid
        )

    # --- Core Handlers ---
    async def on_mode(self, sid, mode):
        self.data[sid]["mode"] = mode

    @staticmethod
    @contextlib.contextmanager
    def detached_shap_state(model):
        """SHAP state on the model (and, for DNN, the inner network) isn't picklable
        (KernelExplainer) or loadable under restricted_loads (shap.Explanation), and
        PredictiveModel.__getstate__ only drops the outer `explainer`. Detach `explainer`
        and `shap_values` for the dump and put them back for later SHAP plots."""
        holders = [h for h in (model, getattr(model, "model", None)) if hasattr(h, "__dict__")]
        saved = [(h, {k: h.__dict__.pop(k) for k in ("explainer", "shap_values") if k in h.__dict__})
                 for h in holders]
        try:
            yield
        finally:
            for h, state in saved:
                h.__dict__.update(state)

    async def on_save_model(self, sid):
        try:
            model = self.data[sid]["model"]
            with self.detached_shap_state(model):
                serialized = model.save_model()
            await self.emit("save_model", serialized, to=sid)
        except Exception as e:
            await self.emit("error", f"Error saving model: {str(e)}", to=sid)

    async def on_refresh_variables(self, sid, data):
        try:
            variableset = VariableSet()
            for param in data:
                name = param["name"]
                dist_param1 = float(param["distParam1"])
                dist_param2 = float(param["distParam2"])
                match param["distribution"]:
                    case "normal":
                        dist = NormalDistribution(dist_param1, dist_param2)
                    case "uniform":
                        dist = UniformDistribution(dist_param1, dist_param2)
                    case "logNormal":
                        dist = LogNormalDistribution(dist_param1, dist_param2)
                    case "beta":
                        dist = BetaDistribution(dist_param1, dist_param2)
                    case "exponential":
                        dist = ExponentialDistribution(dist_param1)
                    case _:
                        raise ValueError(f"Unknown distribution type: {param['distribution']}")

                isTranslated = False
                if "optional" in param and param["optional"] is not None:
                    match param["optional"]:
                        case "bounds":
                            if (
                                "minBound" in param
                                and "maxBound" in param
                                and param["minBound"] is not None
                                and param["maxBound"] is not None
                            ):
                                minBound = float(param["minBound"])
                                maxBound = float(param["maxBound"])
                                dist = dist.fix_bounds(minBound, maxBound)
                                isTranslated = type(dist) is TranslatedDistribution
                        case "moments":
                            if (
                                "mean" in param
                                and "var" in param
                                and param["mean"] is not None
                                and param["var"] is not None
                            ):
                                mean = float(param["mean"])
                                var = float(param["var"])
                                dist = dist.fix_moments(mean, var)
                                isTranslated = type(dist) is TranslatedDistribution
                if isTranslated:
                    param["shift"] = dist.get_shift()
                    param["scale"] = dist.get_scale()
                else:
                    param["shift"] = 0
                    param["scale"] = 1
                P = Variable(name, dist)
                variableset.add(P)
            self.data[sid]["variableset"] = variableset
            await self.emit("shift_scale", data, to=sid)
        except Exception as e:
            await self.emit("error", f"Error refreshing variables: {e}", to=sid)

    async def on_fetch_weather_data(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            latitude = data["latitude"]
            longitude = data["longitude"]
            start_date = data["start_date"]
            end_date = data["end_date"]
            features = data["features"]
            data = await asyncio.to_thread(
                openmeteo.get_openmeteo_data,
                latitude, longitude, start_date, end_date, features
            )
            processed = ppm.preprocess_weather_df(data)
            self.data[sid]["weather_full"] = processed
            export_df = processed.copy()
            if "Datetime" in export_df.columns:
                export_df["Datetime"] = export_df["Datetime"].dt.strftime('%Y-%m-%d %H:%M:%S')
            numeric_only = processed.drop(columns=["Datetime"]).astype(float)
            self.data[sid]["sample"] = numeric_only
            self.data[sid]["variableset"] = get_variableset_from_data(numeric_only)
            await self.emit("sample", export_df.values.tolist(), to=sid)
            await self.emit("features_stats", numeric_only.describe().to_json(), to=sid)
            await self.emit("features_loaded", {"filename": "Weather Data"}, to=sid)
            await self.send_variableset(sid)
            await self.emit("weather_done", to=sid)
        except Exception as e:
            await self.emit("error", f"Error fetching weather data: {str(e)}", to=sid)

    async def on_download_weather_csv(self, sid, data=None):
        try:
            if not await self._check_rate_limit(sid): return
            df = self.data.get(sid, {}).get("weather_full")
            if df is None:
                await self.emit("error", "No weather data has been fetched in this session.", to=sid)
                return
            df = df.copy()
            filename = "weather_data.csv"
            if "Datetime" in df.columns:
                start = df["Datetime"].min().strftime('%Y-%m-%d')
                end = df["Datetime"].max().strftime('%Y-%m-%d')
                filename = f"weather_data_{start}_{end}.csv"
                df["Datetime"] = df["Datetime"].dt.strftime('%Y-%m-%d %H:%M:%S')
                df = df[["Datetime"] + [c for c in df.columns if c != "Datetime"]]
            csv_text = await asyncio.to_thread(df.to_csv, index=False)
            await self.emit("weather_csv", {"filename": filename, "csv": csv_text}, to=sid)
        except Exception as e:
            await self.emit("error", f"Error exporting weather data: {str(e)}", to=sid)

    async def on_qoi_structure(self, sid):
        """Modes/nodes/directions of a modal QoI (f.<mode>, S.<mode>.<node>.<axis> columns),
        for the Exploratory QoI selection; {"modal": False} for any other QoI."""
        qoi = self.data[sid].get("qoi")
        try:
            info = dataclasses.asdict(describe_QoI(qoi))
        except (ValueError, AttributeError, TypeError):
            await self.emit("qoi_structure", {"modal": False}, to=sid)
            return
        await self.emit("qoi_structure", {"modal": True, **info}, to=sid)

    async def on_exploratory_plot(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            df = pd.DataFrame(self.data[sid]["sample"], columns=self.data[sid]["variableset"].variable_names())
            qoi = self.data[sid]["qoi"]
            mode = data.get("mode", "input-output")
            selection = data.get("qoiFilter")
            if selection and mode != "input-input":
                directions = selection.get("directions")
                # No direction ticked means no mode shapes (filtered_QoI reads [] / None as "all").
                include_shapes = bool(selection.get("includeModeShapes", True)) and directions != []
                qoi = filtered_QoI(
                    qoi,
                    modes=selection.get("modes"),
                    directions=directions if include_shapes else None,
                    include_frequencies=bool(selection.get("includeFrequencies", True)),
                    include_mode_shapes=include_shapes,
                )
                if qoi.empty:
                    await self.emit("error", "The QoI selection is empty: pick at least one mode and "
                                    "frequencies or a mode-shape direction.", to=sid)
                    return
            # Annotated cells become unreadable on large matrices.
            n_cells = len(qoi.columns) * (len(df.columns) if mode == "input-output" else len(qoi.columns))
            if mode == "input-input":
                n_cells = len(df.columns) ** 2
            fig = await asyncio.to_thread(plot_correlation, df, qoi, mode=mode, annot=n_cells <= 400)
            binary_data = await self.fig_to_binary(fig)
            await self.emit("exploratory_plot", binary_data, to=sid)
        except Exception as e:
            await self.emit("error", f"Error generating correlation plot: {str(e)}", to=sid)

    async def on_exploratory_plot_scatter(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            df = pd.DataFrame(self.data[sid]["sample"], columns=self.data[sid]["variableset"].variable_names())
            fig = scatter_plot(df, self.data[sid]["qoi"], data["param1"], data["param2"],
                              hue_col=data.get("hue") if data.get("hue") else None)
            binary_data = await self.fig_to_binary(fig)
            await self.emit("exploratory_plot_scatter", binary_data, to=sid)
        except Exception as e:
            await self.emit("error", f"Error generating scatter plot: {str(e)}", to=sid)

    # --- Training & Analysis Handlers ---
    async def on_train(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            m_cfg = data["modelConfig"]
            m_type = m_cfg["modelType"]
            if not m_type: return

            if m_type == "MOSAIC":
                s_feats = self.data[sid]["sample"].columns.tolist()
                s_labels = self.data[sid]["qoi"].columns.tolist()
                variableset = self.data[sid]["variableset"]
            else:
                s_feats = data["selectedFeats"]
                s_labels = data["selectedLabels"]
                variableset = get_variableset_from_data(self.data[sid]["sample"][s_feats])

            x_data = self.data[sid]["sample"][s_feats]
            y_data = self.data[sid]["qoi"][s_labels]

            self.data[sid].update({"selected_sample": x_data, "selected_qoi": y_data, "filtered_variableset": variableset})

            # Blank UI fields mean "use the model default".
            def opt(value, cast):
                return None if value in (None, "") else cast(value)

            def nn_layers():
                return [{
                    "neurons": int(l["numOfNeurons"]), "activation": l["activationFunction"],
                    "dropout": opt(l.get("dropout"), float),
                } for l in m_cfg["nnConfig"]["initConfig"]["layers"]]

            def nn_train_options(with_loss):
                """Options of DNN / MDN / CRPS .train: training stops early when the
                validation loss stops improving."""
                nn_train = m_cfg["nnConfig"]["trainConfig"]
                cfg = {
                    "max_epoch": opt(nn_train.get("max_epoch"), int),
                    "batch_size": opt(nn_train.get("batch_size"), int),
                    "max_patience": opt(nn_train.get("max_patience"), int),
                    "lr": opt(nn_train.get("lr"), float),
                    "weight_decay": opt(nn_train.get("weight_decay"), float),
                    "optimizer": nn_train.get("optimizer") or None,
                    "loss": (nn_train.get("loss") or None) if with_loss else None,
                }
                cfg = {k: v for k, v in cfg.items() if v is not None}
                cfg["device"] = COMPUTE_DEVICE
                return cfg

            # Optional k-fold cross-validation of gPCE / GBT / LinReg before the final fit.
            k_fold = opt(m_cfg.get("kFold"), int)
            cv_cfg = {"k_fold": k_fold} if k_fold and k_fold >= 2 else {}

            model = None
            if m_type == "gPCE":
                p = int(m_cfg["gpcConfig"]["initConfig"]["p"])
                model = gPCE(variableset, s_labels, p=p)
                t_cfg = cv_cfg
            elif m_type == "GBT":
                gbt_train = m_cfg["gbtConfig"]["trainConfig"]
                gbt_args = {}
                if gbt_train.get("maxDepth"):
                    gbt_args["max_depth"] = int(gbt_train["maxDepth"])
                if gbt_train.get("numOfIter"):
                    gbt_args["num_of_iter"] = int(gbt_train["numOfIter"])
                model = GBT(variableset, s_labels, **gbt_args)
                t_cfg = cv_cfg
            elif m_type == "DNN":
                model = DNN(variableset, s_labels, layers=nn_layers(),
                            outputAF=m_cfg["nnConfig"]["initConfig"].get("outputAF") or "none")
                t_cfg = nn_train_options(with_loss=True)
            elif m_type == "LinReg":
                model = LinReg(variableset, s_labels)
                t_cfg = cv_cfg
            elif m_type == "TabPFN":
                tab = m_cfg.get("tabpfnConfig") or {}
                model = TabPFN(variableset, s_labels, n_estimators=opt(tab.get("nEstimators"), int) or 8)
                t_cfg = {"device": COMPUTE_DEVICE, "k_fold": max(opt(tab.get("kFold"), int) or 3, 2)}
            elif m_type in ("MDN", "CRPS"):
                init = {"layers": nn_layers()}
                if m_type == "MDN":
                    init["n_components"] = int(m_cfg["mdnConfig"]["initConfig"]["numComponents"])
                else:
                    init["n_epsilon"] = int(m_cfg["crpsConfig"]["trainConfig"]["numSamplers"])
                # Only Direct Inversion builds an inverse model; every other module (Weather
                # Effect Modeling) stays forward. As in the MCMC modules the features are the
                # parameters and the labels the QoIs, so Q is the user-defined prior of the
                # selected parameters and the QoIs are the model input.
                if self.data[sid].get("mode") == "inverse":
                    variableset = await asyncio.to_thread(self.prior_variableset, sid, s_feats)
                    self.data[sid]["filtered_variableset"] = variableset
                    model = (MDN if m_type == "MDN" else CRPS)(variableset, s_labels, inverse=True, **init)
                else:
                    model = (MDN if m_type == "MDN" else CRPS)(variableset, s_labels, **init)
                # Direct Inversion uses refit_full=True (after early stopping, retrain on all
                # rows for the same number of epochs); Weather Effect Modeling keeps the
                # network with the best validation loss (refit_full=False).
                refit_full = self.data[sid].get("mode") == "inverse"
                t_cfg = dict(nn_train_options(with_loss=False), refit_full=refit_full)
            elif m_type == "MOSAIC":
                svc_cfg = m_cfg["mosaicConfig"]["svcConfig"]
                model = MOSAIC(
                    variableset, s_labels,
                    resolution=float(m_cfg["mosaicConfig"]["resolution"]),
                    max_freq_degree=int(m_cfg["mosaicConfig"]["maxDoaFrequencies"]),
                    max_vect_degree=int(m_cfg["mosaicConfig"]["maxDoaEigenvectors"]),
                    C=float(svc_cfg["C"]), kernel=svc_cfg["kernel"],
                    degree=int(svc_cfg["degree"]), gamma=svc_cfg["gamma"],
                )
                t_cfg = {}

            if model:
                split_args = dict(
                    train_test_ratio=data["splitConfig"]["trainTestRatio"],
                    random_seed=data["splitConfig"]["seed"],
                    split_type=data["splitConfig"]["trainTestSplit"],
                )
                if self.is_inverse_model(model):
                    # Split (parameters, QoIs): the returned "y" are the parameters (model
                    # output) and "x" the QoIs (model input).
                    y_t, y_v, x_t, x_v = model.train_test_split(x_data, y_data, **split_args)
                else:
                    x_t, x_v, y_t, y_v = model.train_test_split(x_data, y_data, **split_args)
                await asyncio.to_thread(functools.partial(model.train, x_t, y_t, **t_cfg))
                if isinstance(model, (MDN, CRPS, TabPFN)):
                    ind_m, over_m = await asyncio.to_thread(self.evaluate_probabilistic, model, y_t, x_v, y_v)
                else:
                    ind_m, over_m = await asyncio.to_thread(model.evaluate_model, y_t, x_v, y_v)
                ind_m = ind_m.to_dict()
                self.data[sid]["model"] = model
                self.data[sid].pop("inverse_posterior", None)
                await self.emit("inverse_posterior_cleared", to=sid)
                self.data[sid]["train_val_split"] = {
                    "x_train": x_t, "x_val": x_v, "y_train": y_t, "y_val": y_v,
                }
                await self.emit("outputQoi", y_t.columns.tolist(), to=sid)
                await self.send_model_io(sid)
                await self.emit("train_result", "Done", to=sid)
                await self.emit("train_metrics", {"individual": ind_m, "overall": over_m}, to=sid)
                if m_type == "MOSAIC":
                    subdomains = await asyncio.to_thread(model.get_number_of_subdomains)
                    await self.emit("mosaic_subdomains", np.asarray(subdomains).astype(int).tolist(), to=sid)
                    await self.send_modal_validation(sid, model, x_v, y_v)
        except Exception as e:
            logging.error(f"Training error: {e}")
            await self.emit("train_result", f"Error: {e}", to=sid)

    async def on_mosaic_variable_space_exploration(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            mode = int(data["mode"])
            # Order is (eigenvectors, space division, correlation); the last two are
            # None when the mode has a single subdomain.
            fig_eigvecs, fig_space, fig_corr = await asyncio.to_thread(
                model.plot_variable_space_exploration, mode
            )
            for event, fig in (
                ("mosaic_space_division_plot", fig_space),
                ("mosaic_reference_eigenvectors_plot", fig_eigvecs),
                ("mosaic_reference_correlation_plot", fig_corr),
            ):
                if fig is not None:
                    await self.emit(event, await self.fig_to_binary(fig), to=sid)
        except Exception as e:
            await self.emit("error", f"Error generating variable space exploration plots: {e}", to=sid)

    async def on_predict(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            m = self.data[sid]["model"]
            pdf = pd.DataFrame(np.array(data, ndmin=2), columns=self.model_input_names(m))
            await self.emit("predict", m.predict(pdf).tolist(), to=sid)
        except Exception as e:
            await self.emit("error", f"Prediction error: {e}", to=sid)

    # --- Direct Inversion: Variable Inversion (posterior of the parameters for a measurement) ---
    def _inverse_model_or_none(self, sid):
        model = self.data[sid].get("model")
        return model if self.is_inverse_model(model) else None

    def _linked_measurements(self, sid, model):
        """The measurements (zmean) as model inputs, via the QoI <-> measurement links.
        Returns (DataFrame with a column per model input, list of unlinked inputs)."""
        inputs = self.model_input_names(model)
        zmean = self.data[sid].get("zmean")
        if zmean is None:
            return None, inputs
        # Without a finalized linkage, QoIs match the measurements of the same name.
        pairs = self.data[sid].get("name_pairs") or [(c, c) for c in zmean.columns]
        link = {qoi: measured for qoi, measured in pairs}
        missing = [n for n in inputs if link.get(n) not in zmean.columns]
        if missing:
            return None, missing
        z = zmean[[link[n] for n in inputs]].apply(pd.to_numeric, errors="coerce")
        z.columns = inputs
        return z.reset_index(drop=True), []

    async def on_inverse_model_info(self, sid):
        model = self._inverse_model_or_none(sid)
        if model is None:
            await self.emit("inverse_model_info", {"ready": False}, to=sid)
            return
        z, missing = self._linked_measurements(sid, model)
        await self.emit("inverse_model_info", {
            "ready": True,
            "modelType": type(model).__name__,
            "inputs": self.model_input_names(model),
            "outputs": self.model_output_names(model),
            "hasMeasurement": self.data[sid].get("zmean") is not None,
            "unlinked": missing,
            "rows": [] if z is None else z.replace({np.nan: None}).to_dict(orient="records"),
        }, to=sid)

    @staticmethod
    def _posterior_summary(samples_df, map_df):
        q = samples_df.quantile([0.025, 0.5, 0.975])
        stats = pd.DataFrame({
            "MAP": map_df.iloc[0] if map_df is not None else np.nan,
            "mean": samples_df.mean(),
            "std": samples_df.std(),
            "q2.5": q.loc[0.025],
            "median": q.loc[0.5],
            "q97.5": q.loc[0.975],
        })
        stats.index.name = "parameter"
        return stats

    async def on_inverse_posterior(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self._inverse_model_or_none(sid)
            if model is None:
                await self.emit("error", "Train or load an MDN/CRPS model in Direct Inversion first.", to=sid)
                return
            outputs = self.model_output_names(model)
            measured, missing = self._linked_measurements(sid, model)
            if measured is None:
                if self.data[sid].get("zmean") is None:
                    await self.emit("error", "Upload the measurement on the Definition Of Measurements step first.", to=sid)
                else:
                    await self.emit("error", f"Link these model QoIs to a measurement first: {missing}", to=sid)
                return
            row = int(data.get("row") or 0)
            if not 0 <= row < len(measured):
                await self.emit("error", f"Measurement row {row + 1} doesn't exist.", to=sid)
                return
            z = measured.iloc[[row]]
            if not np.all(np.isfinite(z.to_numpy(dtype=float))):
                await self.emit("error", f"Measurement row {row + 1} has missing or non-numeric values.", to=sid)
                return
            n_samples = min(max(int(data.get("nSamples") or 2000), 100), 20000)

            def _run():
                samples = np.asarray(model.inference(z, n_samples=n_samples), dtype=float).reshape(n_samples, -1)
                samples_df = pd.DataFrame(samples, columns=outputs)
                warning = None
                try:
                    map_df = model.get_MAP(samples_df)
                except Exception as err:
                    # e.g. a singular KDE when the samples lie on a lower-dimensional set
                    map_df, warning = None, f"MAP estimate unavailable: {err}"
                # The training labels stand for the prior; subsample them for plot speed.
                prior = model.QoI[outputs]
                if len(prior) > 5000:
                    prior = prior.sample(n=5000, random_state=0)
                grid = model.plot_posterior(samples_df, map_point=map_df, X_train=prior)
                try:
                    png = self._render_png(grid)
                finally:
                    plt.close(grid.fig)
                return samples_df, self._posterior_summary(samples_df, map_df), png, warning

            samples_df, stats, png, warning = await asyncio.to_thread(_run)
            self.data[sid]["inverse_posterior"] = {"samples": samples_df, "stats": stats, "measurement": z}
            await self.emit("inverse_posterior", {
                "plot": png,
                "stats": stats.reset_index().replace({np.nan: None}).to_dict(orient="records"),
                "warning": warning,
            }, to=sid)
        except Exception as e:
            logging.error(f"Inverse posterior error: {e}")
            await self.emit("error", f"Inversion error: {e}", to=sid)

    async def on_get_inverse_posterior_samples(self, sid):
        result = self.data[sid].get("inverse_posterior")
        if result is None:
            await self.emit("error", "Run the inversion first.", to=sid)
            return
        await self.emit("inverse_posterior_samples", result["samples"].to_csv(index=False), to=sid)

    async def on_get_inverse_posterior_statistics(self, sid):
        result = self.data[sid].get("inverse_posterior")
        if result is None:
            await self.emit("error", "Run the inversion first.", to=sid)
            return
        await self.emit("inverse_posterior_statistics", result["stats"].to_csv(), to=sid)

    async def on_mean_var(self, sid):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            mean, variance = await asyncio.to_thread(model.get_mean_and_var)
            logging.debug(f"mean={mean}, variance={variance}")
            await self.emit(
                "mean_var", {"mean": mean.tolist(), "variance": variance.tolist()}, to=sid
            )
        except Exception as e:
            logging.error(f"Error computing mean and variance: {str(e)}")
            await self.emit(
                "error", f"Error computing mean and variance: {str(e)}", to=sid
            )
    
    def _shap_data(self, sid):
        """Held-out features for SHAP, so explanations aren't computed on training
        data. Models loaded from file have no stored split and use all samples."""
        split = self.data[sid].get("train_val_split")
        return pd.DataFrame(split["x_val"] if split else self.data[sid]["selected_sample"])

    async def on_shap_beeswarm(self, sid, param_name):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            X_test = self._shap_data(sid)
            fig = await model.plot_shap_beeswarm(X_test=X_test, param_name=param_name, silent=True)
            binary_data = await self.fig_to_binary(fig)
            await self.emit("beeswarm_plot", binary_data, to=sid)
        except Exception as e:
            await self.emit(
                "error", f"Error generating beeswarm plot: {str(e)}", to=sid
            )

    async def on_waterfall_multi(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            values = data
            fig = await model.plot_shap_multiple_waterfalls(X_test=self._shap_data(sid), q=values, silent=True)
            binary_data = await self.fig_to_binary(fig)
            await self.emit("shap_plot_multi", binary_data, to=sid)
        except Exception as e:
            logging.error(f"Error generating multiple waterfall plot: {e}")
            await self.emit(
                "error", f"Error generating multiple waterfall plot: {str(e)}", to=sid
            )

    async def on_waterfall_single(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            qoi = data["qoi"]
            values = data["values"]
            fig = await model.plot_shap_single_waterfall(
                X_test=self._shap_data(sid), q=values, param_name=qoi, silent=True
            )
            binary_data = await self.fig_to_binary(fig)
            await self.emit("shap_plot_single", binary_data, to=sid)
        except Exception as e:
            logging.error(f"Error generating single waterfall plot: {e}")
            await self.emit(
                "error", f"Error generating single waterfall plot: {str(e)}", to=sid
            )

    async def on_sobol(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            m = self.data[sid]["model"]
            p_var, s_idx = await asyncio.to_thread(m.get_sobol_sensitivity, data)
            print(f"Partial Variance:\n{p_var}\nSobol Index:\n{s_idx}")
            self.data[sid].update({"partial_var_df": p_var, "sobol_index_df": s_idx})
            fig = await asyncio.to_thread(m.plot_sobol_sensitivity, self.data[sid]["selected_qoi"], max_index=data)
            await self.emit("sobol", {"partialVariance": p_var.to_dict(), "sobolIndex": s_idx.to_dict()}, to=sid)
            binary_data = await self.fig_to_binary(fig)
            await self.emit("sobol_plot", binary_data, to=sid)
        except Exception as e:
            await self.emit("error", f"Sobol error: {e}", to=sid)

    async def on_sobol_single(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            model = self.data[sid]["model"]
            qoi = data
            if "partial_var_df" not in self.data[sid]:
                p_var, s_idx = await asyncio.to_thread(model.get_sobol_sensitivity)
                self.data[sid].update({"partial_var_df": p_var, "sobol_index_df": s_idx})
            partial_var_df = self.data[sid]["partial_var_df"]
            sobol_index_df = self.data[sid]["sobol_index_df"]
            fig = await asyncio.to_thread(model.plot_sobol_sensitivity, self.data[sid]["selected_qoi"], param_name=qoi)
            binary_data = await self.fig_to_binary(fig)
            await self.emit(
                "sobol",
                {
                    "partialVariance": partial_var_df.to_dict(),
                    "sobolIndex": sobol_index_df.to_dict(),
                },
                to=sid,
            )
            await self.emit("sobol_plot_single", binary_data, to=sid)
        except Exception as e:
            logging.error(f"Error computing single Sobol index: {e}")
            await self.emit(
                "error", f"Error computing single Sobol index: {str(e)}", to=sid
            )

    async def on_shap(self, sid):
        try:
            if not await self._check_rate_limit(sid): return
            m = self.data[sid]["model"]
            df = self._shap_data(sid)
            vals = await m.get_shap_values(df, mean=True)
            await self.emit("shap", vals.values.T.tolist(), to=sid)
        except Exception as e:
            await self.emit("error", f"SHAP error: {e}", to=sid)

    async def on_name_pairs(self, sid, data):
        tuple_list = [tuple(item) for item in data]
        self.data[sid]["name_pairs"] = tuple_list

    @staticmethod
    def _align_to_outputs(df, outputs, label):
        """Order a one-row measurement/sigma frame like the model outputs; frames with
        other column names must already have one column per output, in output order."""
        if set(outputs).issubset(df.columns):
            return df[outputs]
        if df.shape[1] != len(outputs):
            raise ValueError(f"{label} has {df.shape[1]} columns but the model has {len(outputs)} QoIs")
        return df

    def _fit_pod(self, sid, model, sigma_meas, energy):
        """POD of the QoIs and the full-space error covariance for a reduced update: fit
        the POD on the training QoIs, and add the surrogate's error on held-out data (its
        prediction lifted through the POD) to the measurement std."""
        outputs = list(model.QoI_names)
        split = self.data[sid].get("train_val_split")
        if split is not None:
            y_fit = split["y_train"][outputs]
            x_test, y_test = split["x_val"], split["y_val"][outputs]
            error_source = "test split"
        else:
            # An uploaded model has no split from this session; only its training data is stored.
            x_test, y_test = model.samples, model.QoI[outputs]
            y_fit = y_test
            error_source = "training data"
        pod = PODLowRank(energy=energy).fit(y_fit)
        y_pred = np.asarray(model.predict(x_test), dtype=float)
        sig_E = error_std(sigma_meas, y_test.to_numpy(), pod.inverse_transform(pod.transform(y_pred)))
        info = {
            "nQoi": len(outputs), "nReduced": int(pod.m_r_), "energy": energy,
            "retained": float(pod.rho_L_), "errorSource": error_source,
        }
        return pod, sig_E ** 2, info

    async def on_update(self, sid, data):
        if not await self._check_rate_limit(sid): return
        nwalkers = data["nwalkers"]
        nburn = data["nburn"]
        niter = data["niter"]
        try:
            model = self.data[sid]["model"]
            zmean, sigma = self.data[sid]["zmean"], self.data[sid]["sigma"]
            update_kwargs, pod_info = {}, None
            if data.get("podReduction"):
                energy = float(data.get("podEnergy") or 0.98)
                if not 0 < energy <= 1:
                    await self.emit("error", "The POD energy must be in (0, 1], e.g. 0.98.", to=sid)
                    return
                outputs = list(model.QoI_names)
                zmean = self._align_to_outputs(zmean, outputs, "The measurement")
                sigma_flat = self._align_to_outputs(sigma, outputs, "Sigma").values.flatten()
                pod, C_E, pod_info = await asyncio.to_thread(self._fit_pod, sid, model, sigma_flat, energy)
                update_kwargs = {"pod": pod, "C_E": C_E, "model_predicts_reduced": False}
            else:
                sigma_flat = sigma.values.flatten()
            E = generate_stndrn_variable_set(sigma_flat)
            dt = DigitalTwin(model, E)
            untrack = self._track_mcmc_progress(sid, dt, nwalkers, nburn, niter)
            try:
                await asyncio.to_thread(
                    functools.partial(dt.update, zmean, nwalkers, nburn, niter, **update_kwargs)
                )
            finally:
                untrack()
            # get_MAP/plot_MCMC evaluate the model many times, so keep them off the event loop.
            map = await asyncio.to_thread(dt.get_MAP)
            fig_mcmc = await asyncio.to_thread(dt.plot_MCMC, self.data[sid]["sample"], map=True)
            means_df, variances_df = await asyncio.to_thread(dt.get_mean_and_var_of_posterior)
            self.data[sid]["dt"] = dt
            await self.emit(
                "update",
                {
                    "mcmc": await self.fig_to_binary(fig_mcmc),
                    "mean": means_df.to_dict(),
                    "variance": variances_df.to_dict(),
                    "map": map.to_dict(),
                    "pod": pod_info,
                },
                to=sid,
            )
            # The animation reads the prior by column position.
            sample = self.data[sid]["sample"]
            names = dt.model.Q.variable_names()
            prior = sample[names] if set(names).issubset(sample.columns) else sample
            await self.send_mcmc_animation(
                sid, lambda path: dt.animate_MCMC(prior, filename=path, map=True)
            )
        except Exception as e:
            await self.emit("error", str(e), to=sid)

    async def on_get_posterior_samples(self, sid):
        try:
            dt = self.data[sid]["dt"]
            post_samples_df = await asyncio.to_thread(dt.get_posterior_samples)
            await self.emit("posterior_samples", post_samples_df.to_csv(index=False), to=sid)
        except Exception as e:
            await self.emit("error", str(e), to=sid)

    async def on_get_posterior_statistics(self, sid):
        try:
            dt = self.data[sid]["dt"]
            means_df, variances_df = await asyncio.to_thread(dt.get_mean_and_var_of_posterior)
            map_df = await asyncio.to_thread(dt.get_MAP)
            stats_df = pd.concat([means_df, variances_df, map_df], ignore_index=True)
            stats_df.insert(0, "statistic", ["mean", "variance", "map"])
            await self.emit("posterior_statistics", stats_df.to_csv(index=False), to=sid)
        except Exception as e:
            await self.emit("error", str(e), to=sid)

    # --- Multi-Model Handlers ---
    async def on_add_model(self, sid, data):
        try:
            retrieved_file, name = await self.recieve_chunks(sid, data)
            if retrieved_file is not None:
                model = await asyncio.to_thread(restricted_loads, retrieved_file)
                if "models" not in self.data[sid]:
                    self.data[sid]["models"] = {}
                self.data[sid]["models"][name] = {"model": model}
                await self.emit("models", self.format_models(self.data[sid]["models"]), to=sid)
        except Exception as e:
            logging.error(f"Error adding model: {e}")
            await self.emit("error", f"Error adding model: {str(e)}", to=sid)

    async def on_load_zmean_multi(self, sid, data):
        try:
            name = data["name"]
            model_name = data["model_name"]
            csv_text = data["data"]
            self.data[sid]["models"][model_name]["zmean"] = pd.read_csv(io.StringIO(csv_text))
            await self.send_multi_measurements(sid)
            await self.emit("zmean_loaded", {"filename": name}, to=sid)
        except Exception as e:
            await self.emit(
                "error", f"Error handling event load_zmean_multi: {str(e)}", to=sid
            )

    async def on_load_sigma_multi(self, sid, data):
        try:
            name = data["name"]
            model_name = data["model_name"]
            csv_text = data["data"]
            self.data[sid]["models"][model_name]["sigma"] = pd.read_csv(io.StringIO(csv_text))
            await self.send_multi_measurements(sid)
            await self.emit("sigma_loaded", {"filename": name}, to=sid)
        except Exception as e:
            await self.emit(
                "error", f"Error handling event load_sigma_multi: {str(e)}", to=sid
            )

    async def on_create_joint(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            models = [obj["model"] for obj in self.data[sid]["models"].values()]
            self.data[sid]["joint_manager"] = JointManager(models, data)
            await self.emit("joint_created", to=sid)
        except Exception as e:
            logging.error(f"Error creating joint manager: {e}")
            await self.emit("error", f"Error creating joint manager: {e}", to=sid)

    async def on_get_multi_data(self, sid, data):
        if not await self._check_rate_limit(sid): return
        index = data["index"]
        try:
            joint_manager = self.data[sid]["joint_manager"]
            if joint_manager is not None:
                # MAP computation evaluates the models many times; keep it off the event loop.
                map, means_df, variances_df, posterior_samples = await asyncio.to_thread(
                    joint_manager.get_data_of_model, index
                )
                self.data[sid]["posterior_samples"] = posterior_samples
                model_names = list(self.data[sid]["models"].keys())
                figs = await asyncio.to_thread(
                    functools.partial(joint_manager.plot_multimodel_MCMC, model_names=model_names)
                )
                binary_figs = [await self.fig_to_binary(fig) for fig in figs]
                await self.emit(
                    "update",
                    {
                        "mcmc": binary_figs[index],
                        "mean": means_df.to_dict(),
                        "variance": variances_df.to_dict(),
                        "map": map.to_dict(),
                    },
                    to=sid,
                )
                await self.emit("update_multi", binary_figs, to=sid)
                await self.send_mcmc_animation(
                    sid, functools.partial(self._render_joint_animation, joint_manager, index)
                )
            else:
                await self.emit("error", "Joint manager not found", to=sid)
        except Exception as e:
            await self.emit("error", str(e), to=sid)

    async def on_update_multi(self, sid, data):
        try:
            if not await self._check_rate_limit(sid): return
            means = [obj["zmean"] for obj in self.data[sid]["models"].values()]
            sigmas = [obj["sigma"] for obj in self.data[sid]["models"].values()]
            joint_manager = self.data[sid]["joint_manager"]
            # The Update page's settings are shared with the single-model update; only the
            # MCMC ones apply here (JointManager has no POD-reduced update).
            mcmc = {key: int(data[key]) for key in ("nwalkers", "nburn", "niter")}
            untrack = self._track_mcmc_progress(sid, joint_manager, **mcmc)
            try:
                await asyncio.to_thread(
                    functools.partial(joint_manager.update, means, sigmas, **mcmc)
                )
            finally:
                untrack()
            await self.emit("update_done", to=sid)
        except Exception as e:
            await self.emit("error", str(e), to=sid)

    # --- Climate Resilience Handlers ---
    _CLIMATE_VARIABLE_LABELS = {
        "tasmax": "Maximum Temperature [°C]",
        "tasmin": "Minimum Temperature [°C]",
        "pr": "Precipitation [mm]",
        "sfcWind": "Wind Speed [ms⁻¹]",
    }
    _CLIMATE_OUTPUT_LABELS = {
        "FC": "Factor of Change of Characteristic value",
        "Charact": "Characteristic Value",
        "Mean": "Mean Value",
        "Cov": "Coefficient of Variation",
    }

    async def _generate_climate_report_bytes(self, sid, data):
        report = self.data[sid].get("climate_report")
        if not report:
            raise ValueError("Run the climate analysis before saving a report.")

        location = self.data[sid].get("location_data", {})

        styles = getSampleStyleSheet()
        elements = [
            Paragraph("Climate Exposure Report", styles["Title"]),
            Spacer(1, 12),
            Paragraph(f"Building: {data.get('building_name', '')}", styles["Normal"]),
            Paragraph(f"Address: {data.get('address', '')}", styles["Normal"]),
            Paragraph(f"Author: {data.get('author', '')}", styles["Normal"]),
            Paragraph(f"Owner: {data.get('owner', '')}", styles["Normal"]),
            Paragraph(f"Location: {location.get('city', '')}, {location.get('country', '')}", styles["Normal"]),
            Paragraph(
                "Indicator: {} — {}".format(
                    self._CLIMATE_OUTPUT_LABELS.get(report["output"], report["output"]),
                    self._CLIMATE_VARIABLE_LABELS.get(report["variable"], report["variable"]),
                ),
                styles["Normal"],
            ),
            Spacer(1, 16),
        ]

        chart_png = await self.fig_to_binary(report["figure"])
        elements.append(RLImage(io.BytesIO(chart_png), width=460, height=290))
        elements.append(Spacer(1, 16))

        table_df = report["table"]
        table_rows = [["Model"] + table_df.columns.tolist()]
        table_rows += [[str(idx)] + [f"{val:.3f}" for val in row.values] for idx, row in table_df.iterrows()]
        pdf_table = RLTable(table_rows, hAlign="LEFT")
        pdf_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
            ("FONTSIZE", (0, 0), (-1, -1), 6),
            ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
        ]))
        elements.append(pdf_table)

        buf = io.BytesIO()
        doc = SimpleDocTemplate(buf, pagesize=landscape(A4))
        doc.build(elements)
        buf.seek(0)
        return buf.read()

    async def on_get_climate_report_pdf(self, sid, data):
        try:
            pdf_bytes = await self._generate_climate_report_bytes(sid, data)
            pdf_base64 = base64.b64encode(pdf_bytes).decode("utf-8")
            await self.emit("climate_report_pdf", {"filename": "Climate_Exposure_Report.pdf", "file": pdf_base64}, to=sid)
        except Exception as e:
            error_line = f"{e.__class__.__name__} on line {sys.exc_info()[-1].tb_lineno}: {e}"
            print(error_line)
            await self.emit("error", error_line, to=sid)

    async def on_validate_location_climate(self, sid, data):
        longitude = data.get("longitude")
        latitude = data.get("latitude")
        try:
            city, country = cr.coordinate_check(latitude, longitude)
            self.data[sid]["location_data"] = {
                "city": city,
                "country": country,
            }
            folium_map = bimquake.get_map(latitude, longitude, city, country)
            # Served from /maps/<key> rather than sent as srcdoc - see handlers/map_store.py
            map_key = map_store.put(folium_map.render(), replaces=self.data[sid].get("map_key"))
            self.data[sid]["map_key"] = map_key
            await self.emit("plotly_map", f"/maps/{map_key}", to=sid)
            await self.emit(
                "location_data",
                {
                    "module": "climate",
                    "city": self.data[sid]["location_data"]["city"],
                    "country": self.data[sid]["location_data"]["country"],
                },
                to=sid,
            )
        except Exception as e:
            print(f"An error occurred: {e}")
            await self.emit("error", str(e), to=sid)

    async def on_select_climate_data(self, sid, data):
        _BDATA_STRUCT = {'f8': ('d', 8), 'f4': ('f', 4), 'i4': ('i', 4), 'u4': ('I', 4), 'i2': ('h', 2), 'u2': ('H', 2)}

        def _decode_bdata(obj):
            """Recursively decode plotly 6.x binary-encoded arrays to plain Python lists.
            Plotly 6.x stores numpy arrays as {'dtype': 'f8', 'bdata': '<base64>'};
            Plotly.js 2.x cannot parse this format, so they are decoded to plain lists."""
            if isinstance(obj, dict):
                if 'bdata' in obj and 'dtype' in obj and obj['dtype'] in _BDATA_STRUCT:
                    fmt, size = _BDATA_STRUCT[obj['dtype']]
                    raw = base64.b64decode(obj['bdata'])
                    return list(struct.unpack(f'{len(raw)//size}{fmt}', raw))
                return {k: _decode_bdata(v) for k, v in obj.items()}
            if isinstance(obj, list):
                return [_decode_bdata(x) for x in obj]
            return obj
        def _fig_to_json(fig):
            """Serialize a Plotly figure to JSON with plain numeric arrays (Plotly.js 2.x/3.x compatible)."""
            return json.dumps(_decode_bdata(fig.to_dict()))
        try:
            lat = data.get("latitude", 43.7696)
            lon = data.get("longitude", 11.2558)
            scenario = data.get("experiment", "historical")
            variable = data.get("variable", "tasmin")
            value = data.get("value", "Mean")
            models = data.get("models", [])
            figure, table = cp.get_figure_and_table(lat, lon, scenario, variable, value, models)
            figure_json = _fig_to_json(figure)
            await self.emit("climate_selection_result", figure_json, to=sid)
            if table is not None:
                table_data = {
                    "columns": ["Model"] + table.columns.tolist(),
                    "rows": [[str(idx)] + [round(float(val), 3) for val in row.values] for idx, row in table.iterrows()]
                }
                await self.emit("climate_table_result", table_data, to=sid)
        except KeyError as e:
            print(f"KeyError: {e}")
            await self.emit("error", "No climate data available", to=sid)

    async def on_process_climate_data(self, sid, data):
        try:
            lat = data.get("lat")
            lon = data.get("lon")
            experiment = data.get("experiment")
            variable = data.get("variable")
            output = data.get("value", "Mean")
            models = data.get("models", [])

            figure, table = cp.get_figure_and_table(lat, lon, experiment, variable, output, models)
            if figure is None or table is None:
                await self.emit("error", "No climate data available for the selected parameters.", to=sid)
                return

            self.data[sid]["climate_report"] = {
                "figure": figure,
                "table": table,
                "experiment": experiment,
                "variable": variable,
                "output": output,
            }
            await self.emit("processed_climate_data", to=sid)
        except Exception as e:
            error_line = f"{e.__class__.__name__} on line {sys.exc_info()[-1].tb_lineno}: {e}"
            print(error_line)
            await self.emit("error", error_line, to=sid)

    # --- Demo Handlers ---
    async def on_data_driven_demo(self, sid):
        try:
            # Nonlinear temperature -> frequency example, as in weather_effect_substraction.ipynb:
            # gPCE (p=4, 9-fold CV) on the first 80% of the rows; the training split is the
            # healthy reference and the last 20% (test split) the monitoring period.
            d_path = os.path.join(BASE_DIR, "demo/data/nonlinear")
            x_name, y_name = "example_nonlinear_x.csv", "example_nonlinear_y.csv"
            x_df = read_table_csv(os.path.join(d_path, x_name))
            y_df = read_table_csv(os.path.join(d_path, y_name))
            m = gPCE(get_variableset_from_data(x_df), y_df.columns.tolist(), p=4)
            x_t, x_v, y_t, y_v = m.train_test_split(
                x_df, y_df, train_test_ratio=0.8, random_seed=1997, split_type="no_shuffle"
            )
            await asyncio.to_thread(m.train, x_t, y_t, k_fold=9)
            self.ensure_dataframes(m)
            ind_m, over_m = await asyncio.to_thread(m.evaluate_model, y_t, x_v, y_v)

            self.data[sid].update({
                "model": m, "variableset": m.Q, "filtered_variableset": m.Q,
                "sample": x_df, "qoi": y_df,
                "selected_sample": x_df, "selected_qoi": y_df,
                "train_val_split": {"x_train": x_t, "x_val": x_v, "y_train": y_t, "y_val": y_v},
                "subtract_input": x_v, "subtract_output": y_v,
            })
            await self.send_model(sid)
            await self.emit("train_metrics", {"individual": ind_m.to_dict(), "overall": over_m}, to=sid)
            await self.emit("subtract_input", self.monitoring_summary(x_v), to=sid)
            await self.emit("subtract_output", self.monitoring_summary(y_v), to=sid)
            await self.emit("monitoring_input_loaded", {"filename": f"{x_name} (test split)"}, to=sid)
            await self.emit("monitoring_output_loaded", {"filename": f"{y_name} (test split)"}, to=sid)
            await self.emit("demo_done", to=sid)
        except Exception as e:
            logging.error(f"Weather Effect Demo error: {e}")
            await self.emit("error", f"Demo error: {e}", to=sid)

    async def on_hybrid_demo(self, sid):
        try:
            d_path = os.path.join(BASE_DIR, "demo/data/spring_data")
            with open(os.path.join(d_path, "spring1.ddpm"), "rb") as f:
                m = pickle.load(f)
            self.data[sid].update({
                "model": m, "variableset": m.Q, "qoi": m.QoI, "selected_qoi": m.QoI,
                "sample": m.samples, "selected_sample": m.samples,
                "zmean": pd.read_csv(os.path.join(d_path, "z_spring1_df.csv")),
                "sigma": pd.read_csv(os.path.join(d_path, "sigma_spring1.csv"))
            })
            await self.send_model(sid)
            await self.emit("zmean", self.data[sid]["zmean"].to_dict(), to=sid)
            await self.emit("sigma", self.data[sid]["sigma"].to_dict(), to=sid)
            await self.emit("demo_done", to=sid)
        except Exception as e:
            await self.emit("error", f"Hybrid Demo error: {e}", to=sid)

    async def on_inverse_demo(self, sid):
        try:
            # Spring 1 toy problem: an inverse MDN (t_1 -> m1, k1) trained as in
            # inverse_toy_example.ipynb, pre-trained instead of running the training loop.
            d_path = os.path.join(BASE_DIR, "demo/data/spring_data")
            x_df = pd.read_csv(os.path.join(d_path, "spring1_x_df.csv"))
            y_df = pd.read_csv(os.path.join(d_path, "spring1_y_df.csv"))
            with open(os.path.join(d_path, "spring1_inverse.inv"), "rb") as f:
                model = await asyncio.to_thread(restricted_loads, f.read())
            self.ensure_dataframes(model)
            # Same split as the training: the "y" are the parameters, the "x" the QoIs.
            # train_test_split overwrites samples/QoI with its (forward-ordered) arguments;
            # keep the inverse model's training frames (QoIs, parameters).
            trained_frames = (model.samples, model.QoI)
            y_t, y_v, x_t, x_v = model.train_test_split(
                x_df, y_df, train_test_ratio=0.8, random_seed=1997, split_type="no_shuffle"
            )
            model.samples, model.QoI = trained_frames
            ind_m, over_m = await asyncio.to_thread(self.evaluate_probabilistic, model, y_t, x_v, y_v)

            self.data[sid].pop("inverse_posterior", None)
            self.data[sid].pop("name_pairs", None)
            await self.emit("inverse_posterior_cleared", to=sid)
            self.data[sid].update({
                "model": model, "variableset": model.Q, "filtered_variableset": model.Q,
                "sample": x_df, "qoi": y_df,
                "selected_sample": x_df, "selected_qoi": y_df,
                "train_val_split": {"x_train": x_t, "x_val": x_v, "y_train": y_t, "y_val": y_v},
                "zmean": pd.read_csv(os.path.join(d_path, "z_spring1_df.csv")),
            })
            await self.send_model(sid)
            await self.emit("train_metrics", {"individual": ind_m.to_dict(), "overall": over_m}, to=sid)
            await self.emit("zmean", self.data[sid]["zmean"].to_dict(), to=sid)
            await self.emit("demo_done", to=sid)
        except Exception as e:
            logging.error(f"Direct Inversion Demo error: {e}")
            await self.emit("error", f"Direct Inversion Demo error: {e}", to=sid)

    async def on_multi_model_demo(self, sid):
        try:
            model1_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/Spring1_model.sm")
            )
            model2_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/Spring2_model.sm")
            )

            zm1_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/z_spring1_df.csv")
            )
            zm2_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/z_spring2_df.csv")
            )
            sigma1_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/sigma_spring1.csv")
            )
            sigma2_path = os.path.abspath(
                os.path.join(BASE_DIR, "demo/data/spring_data/sigma_spring2.csv")
            )

            join = {"joint_m1_m2": ["m1", "m2"], "joint_k1_k2": ["k1", "k2"]}

            with open(model1_path, "rb") as f:
                model1 = pickle.load(f)
            with open(model2_path, "rb") as f:
                model2 = pickle.load(f)
            self.data[sid]["models"] = {
                "model1": {"model": model1},
                "model2": {"model": model2},
            }
            await self.emit(
                "models", self.format_models(self.data[sid]["models"]), to=sid
            )

            self.data[sid]["joint_manager"] = JointManager([model1, model2], join)
            await self.emit("joint_created", {"connections": join}, to=sid)
            zm1_df = pd.read_csv(zm1_path)
            zm2_df = pd.read_csv(zm2_path)
            self.data[sid]["models"]["model1"]["zmean"] = zm1_df
            self.data[sid]["models"]["model2"]["zmean"] = zm2_df
            sigma1_df = pd.read_csv(sigma1_path)
            sigma2_df = pd.read_csv(sigma2_path)
            self.data[sid]["models"]["model1"]["sigma"] = sigma1_df
            self.data[sid]["models"]["model2"]["sigma"] = sigma2_df
            await self.send_multi_measurements(sid)
            await self.emit("demo_done", to=sid)
        except Exception as e:
            logging.error(f"Error running multi-model demo: {e}")
            await self.emit("error", str(e), to=sid)

    async def on_mosaic_demo(self, sid):
        try:
            # Two-variable MOSAIC toy problem.
            d_path = os.path.join(BASE_DIR, "demo/data/mosaic")
            x_df = pd.read_csv(os.path.join(d_path, "mosaic_toy_2_x_df.csv"))
            y_df = pd.read_csv(os.path.join(d_path, "mosaic_toy_2_y_df.csv"))

            # Use the pre-trained model instead of running the training loop.
            with open(os.path.join(d_path, "model.msic"), "rb") as f:
                model = await asyncio.to_thread(restricted_loads, f.read())
            variableset = model.Q
            x_t, x_v, y_t, y_v = model.train_test_split(
                x_df, y_df, train_test_ratio=0.8, random_seed=1997, split_type="shuffle"
            )
            ind_m, over_m = await asyncio.to_thread(model.evaluate_model, y_t, x_v, y_v)

            self.data[sid].update({
                "model": model, "variableset": variableset,
                "sample": x_df, "qoi": y_df,
                "selected_sample": x_t, "selected_qoi": y_t,
                "train_val_split": {"x_train": x_t, "x_val": x_v, "y_train": y_t, "y_val": y_v},
                "zmean": pd.read_csv(os.path.join(d_path, "mosaic_toy_2_z_m_df.csv")),
                "sigma": pd.read_csv(os.path.join(d_path, "mosaic_toy_2_sigma.csv")),
            })

            await self.send_model(sid)
            await self.emit("sample", x_df.to_numpy().tolist(), to=sid)
            await self.emit("qoi", y_df.describe().to_json(), to=sid)
            await self.send_modes_and_nodes(sid, y_df)
            await self.emit("features_stats", x_df.describe().to_json(), to=sid)
            await self.emit("outputQoi", y_t.columns.tolist(), to=sid)
            await self.emit("train_metrics", {"individual": ind_m.to_dict(), "overall": over_m}, to=sid)
            await self.send_modal_validation(sid, model, x_v, y_v)
            await self.emit("zmean", self.data[sid]["zmean"].to_dict(), to=sid)
            await self.emit("sigma", self.data[sid]["sigma"].to_dict(), to=sid)
            await self.emit("demo_done", to=sid)
        except Exception as e:
            logging.error(f"MOSAIC Demo error: {e}")
            await self.emit("error", f"MOSAIC Demo error: {e}", to=sid)

