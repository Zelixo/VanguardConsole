import customtkinter as ctk
import socket
import ssl
import threading
import time
import requests
import keyring
from datetime import datetime
import re
import os
import json

# Configuration
CONFIG_FILE = "console_config.json"
DEFAULT_CONFIG = {
    "streamer_host": "localhost",
    "streamer_port": 5001,
    "streamer_pass": "vanguard_secret",
    "soap_url": "http://localhost:7878",
    "soap_user": "admin",
    "macros": [
        {"name": "Server Info", "commands": [".server info"], "prompts": []},
        {"name": "Broadcast", "commands": [".announce {0}"], "prompts": ["Message"]}
    ]
}

COMMON_COMMANDS = [
    {"name": "Teleport to Loc", "cmd": ".tele {0}", "prompts": "Location Name"},
    {"name": "Tele Player to Me", "cmd": ".tele name {0}", "prompts": "Player Name"},
    {"name": "Send Gold", "cmd": ".send money {0} \"{1}\" \"{2}\" {3}", "prompts": "Player Name, Subject, Message, Gold [x10000]"},
    {"name": "Ban Account", "cmd": ".account ban {0} {1} {2}", "prompts": "Account, Duration (e.g. 1h), Reason"},
    {"name": "Add Item", "cmd": ".additem {0} {1}", "prompts": "Item ID, Count"},
    {"name": "Set Level", "cmd": ".levelup {0}", "prompts": "Levels to add"},
]

class MultiInputDialog(ctk.CTkToplevel):
    def __init__(self, master, title, prompts, callback):
        super().__init__(master)
        self.title(title)
        self.geometry("400x" + str(100 + len(prompts) * 60))
        self.callback = callback
        self.entries = {}
        self.prompts = prompts

        self.attributes("-topmost", True)
        self.grab_set()

        for i, prompt in enumerate(prompts):
            ctk.CTkLabel(self, text=prompt + ":").pack(pady=(10, 0), padx=20, anchor="w")
            entry = ctk.CTkEntry(self)
            entry.pack(pady=5, padx=20, fill="x")
            self.entries[prompt] = entry

        ctk.CTkButton(self, text="Execute", command=self.on_submit).pack(pady=20)
        self.entries[prompts[0]].focus()
        self.bind("<Return>", lambda e: self.on_submit())

    def on_submit(self):
        results = [self.entries[p].get() for p in self.prompts]
        self.destroy()
        self.callback(results)

class VanguardConsole(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Vanguard Remote Console")
        self.geometry("1200x850")
        ctk.set_appearance_mode("dark")
        self.load_config()
        
        self.command_history = []
        self.history_index = -1
        self.all_logs = [] 
        
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.tabview = ctk.CTkTabview(self)
        self.tabview.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")

        self.tab_dash = self.tabview.add("Dashboard")
        self.tab_logs = self.tabview.add("Live Logs")
        self.tab_build = self.tabview.add("Macro Builder")

        self.setup_dashboard_tab()
        self.setup_logs_tab()
        self.setup_builder_tab()

        self.streaming_thread = threading.Thread(target=self.run_streaming_client, daemon=True)
        self.streaming_thread.start()

    def setup_dashboard_tab(self):
        self.tab_dash.grid_columnconfigure(0, weight=3)
        self.tab_dash.grid_columnconfigure(1, weight=1)
        self.tab_dash.grid_rowconfigure(0, weight=1)

        self.dash_left = ctk.CTkFrame(self.tab_dash)
        self.dash_left.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")
        self.dash_left.grid_columnconfigure(0, weight=1)
        self.dash_left.grid_rowconfigure(0, weight=1)

        self.console_view = ctk.CTkTextbox(self.dash_left, state="disabled", font=("Consolas", 12))
        self.console_view.grid(row=0, column=0, padx=5, pady=5, sticky="nsew")

        self.cmd_input_frame = ctk.CTkFrame(self.dash_left)
        self.cmd_input_frame.grid(row=1, column=0, padx=5, pady=5, sticky="ew")
        self.cmd_input_frame.grid_columnconfigure(0, weight=1)

        self.cmd_entry = ctk.CTkEntry(self.cmd_input_frame, placeholder_text="Enter server command...")
        self.cmd_entry.grid(row=0, column=0, padx=5, pady=5, sticky="ew")
        self.cmd_entry.bind("<Return>", self.send_command)
        self.cmd_entry.bind("<Up>", self.history_up)
        self.cmd_entry.bind("<Down>", self.history_down)
        self.send_btn = ctk.CTkButton(self.cmd_input_frame, text="Execute", width=100, command=self.send_command)
        self.send_btn.grid(row=0, column=1, padx=5, pady=5)

        self.sidebar = ctk.CTkFrame(self.tab_dash, width=250)
        self.sidebar.grid(row=0, column=1, padx=5, pady=5, sticky="nsew")

        self.status_label = ctk.CTkLabel(self.sidebar, text="Stream: Disconnected", text_color="red")
        self.status_label.pack(pady=10)

        ctk.CTkLabel(self.sidebar, text="Server Config", font=("Arial", 14, "bold")).pack(pady=5)
        self.ip_entry = ctk.CTkEntry(self.sidebar, placeholder_text="Server IP")
        self.ip_entry.insert(0, self.config.get("streamer_host", "localhost"))
        self.ip_entry.pack(pady=2, padx=10, fill="x")

        self.user_entry = ctk.CTkEntry(self.sidebar, placeholder_text="SOAP User")
        self.user_entry.insert(0, self.config.get("soap_user", "admin"))
        self.user_entry.pack(pady=2, padx=10, fill="x")

        self.pass_entry = ctk.CTkEntry(self.sidebar, placeholder_text="SOAP Password", show="*")
        self.pass_entry.pack(pady=2, padx=10, fill="x")

        ctk.CTkButton(self.sidebar, text="Save & Connect", command=self.save_server_config).pack(pady=10, padx=10)

        ctk.CTkLabel(self.sidebar, text="Macro Buttons", font=("Arial", 14, "bold")).pack(pady=10)
        self.macro_frame = ctk.CTkScrollableFrame(self.sidebar)
        self.macro_frame.pack(fill="both", expand=True, padx=5, pady=5)
        self.render_macros()

    def setup_logs_tab(self):
        self.tab_logs.grid_columnconfigure(0, weight=1)
        self.tab_logs.grid_rowconfigure(1, weight=1)
        self.log_filter_entry = ctk.CTkEntry(self.tab_logs, placeholder_text="Filter logs...")
        self.log_filter_entry.grid(row=0, column=0, padx=10, pady=5, sticky="ew")
        self.log_filter_entry.bind("<KeyRelease>", self.apply_filter)
        self.log_view = ctk.CTkTextbox(self.tab_logs, state="disabled", font=("Consolas", 12))
        self.log_view.grid(row=1, column=0, padx=10, pady=5, sticky="nsew")
        ctk.CTkButton(self.tab_logs, text="Clear Logs", command=self.clear_logs).grid(row=2, column=0, pady=5)

    def setup_builder_tab(self):
        self.tab_build.grid_columnconfigure(0, weight=1)
        self.tab_build.grid_columnconfigure(1, weight=1)

        # Left Column: Library
        lib_frame = ctk.CTkFrame(self.tab_build)
        lib_frame.grid(row=0, column=0, padx=10, pady=10, sticky="nsew")
        ctk.CTkLabel(lib_frame, text="Command Library", font=("Arial", 16, "bold")).pack(pady=10)
        for cmd in COMMON_COMMANDS:
            btn = ctk.CTkButton(lib_frame, text=cmd["name"], fg_color="#3B3B3B", 
                               command=lambda c=cmd: self.load_library_cmd(c))
            btn.pack(pady=2, padx=10, fill="x")

        # Right Column: Editor
        edit_frame = ctk.CTkFrame(self.tab_build)
        edit_frame.grid(row=0, column=1, padx=10, pady=10, sticky="nsew")
        ctk.CTkLabel(edit_frame, text="Macro Editor", font=("Arial", 16, "bold")).pack(pady=10)
        
        self.editing_index = -1
        self.new_macro_name = ctk.CTkEntry(edit_frame, placeholder_text="Macro Name")
        self.new_macro_name.pack(pady=5, padx=10, fill="x")
        self.new_macro_cmd = ctk.CTkEntry(edit_frame, placeholder_text="Template (e.g. .tele {0})")
        self.new_macro_cmd.pack(pady=5, padx=10, fill="x")
        self.new_macro_prompts = ctk.CTkEntry(edit_frame, placeholder_text="Prompts (e.g. Player, Location)")
        self.new_macro_prompts.pack(pady=5, padx=10, fill="x")

        btn_row = ctk.CTkFrame(edit_frame, fg_color="transparent")
        btn_row.pack(pady=10)
        self.save_macro_btn = ctk.CTkButton(btn_row, text="Save Macro", command=self.save_macro_from_builder)
        self.save_macro_btn.pack(side="left", padx=5)
        ctk.CTkButton(btn_row, text="Clear", command=self.clear_editor).pack(side="left", padx=5)

        ctk.CTkLabel(edit_frame, text="Current Macros (Click to Edit)", font=("Arial", 12)).pack(pady=10)
        self.delete_macro_frame = ctk.CTkScrollableFrame(edit_frame, height=300)
        self.delete_macro_frame.pack(fill="x", padx=10, pady=10)
        self.render_delete_macros()

    def load_library_cmd(self, cmd_data):
        self.clear_editor()
        self.new_macro_name.insert(0, cmd_data["name"])
        self.new_macro_cmd.insert(0, cmd_data["cmd"])
        self.new_macro_prompts.insert(0, cmd_data["prompts"])

    def clear_editor(self):
        self.editing_index = -1
        self.new_macro_name.delete(0, "end")
        self.new_macro_cmd.delete(0, "end")
        self.new_macro_prompts.delete(0, "end")
        self.save_macro_btn.configure(text="Save Macro")

    def save_macro_from_builder(self):
        name = self.new_macro_name.get().strip()
        cmd = self.new_macro_cmd.get().strip()
        prompts_str = self.new_macro_prompts.get().strip()
        if not name or not cmd: return

        prompts = [p.strip() for p in prompts_str.split(",")] if prompts_str else []
        macro_data = {"name": name, "commands": [cmd], "prompts": prompts}

        if self.editing_index >= 0:
            self.config["macros"][self.editing_index] = macro_data
        else:
            self.config["macros"].append(macro_data)
        
        self.save_config()
        self.render_macros()
        self.render_delete_macros()
        self.clear_editor()

    def edit_macro(self, index):
        self.clear_editor()
        macro = self.config["macros"][index]
        self.editing_index = index
        self.new_macro_name.insert(0, macro["name"])
        self.new_macro_cmd.insert(0, macro["commands"][0])
        self.new_macro_prompts.insert(0, ", ".join(macro["prompts"]))
        self.save_macro_btn.configure(text="Update Macro")

    def delete_macro(self, index):
        del self.config["macros"][index]
        self.save_config()
        self.render_macros()
        self.render_delete_macros()

    def render_delete_macros(self):
        for widget in self.delete_macro_frame.winfo_children(): widget.destroy()
        for i, macro in enumerate(self.config.get("macros", [])):
            row = ctk.CTkFrame(self.delete_macro_frame, fg_color="transparent")
            row.pack(fill="x", pady=1)
            ctk.CTkButton(row, text=macro["name"], anchor="w", fg_color="#2B2B2B", 
                         command=lambda idx=i: self.edit_macro(idx)).pack(side="left", fill="x", expand=True)
            ctk.CTkButton(row, text="X", width=30, fg_color="red", hover_color="darkred",
                         command=lambda idx=i: self.delete_macro(idx)).pack(side="right", padx=2)

    def load_config(self):
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r") as f: self.config = json.load(f)
            except: self.config = DEFAULT_CONFIG
        else:
            self.config = DEFAULT_CONFIG
            self.save_config()

    def save_config(self):
        with open(CONFIG_FILE, "w") as f: json.dump(self.config, f, indent=4)

    def render_macros(self):
        for widget in self.macro_frame.winfo_children(): widget.destroy()
        for macro in self.config.get("macros", []):
            btn = ctk.CTkButton(self.macro_frame, text=macro["name"], command=lambda m=macro: self.run_macro(m))
            btn.pack(pady=2, fill="x")

    def run_macro(self, macro):
        if not macro.get("prompts"):
            self.execute_soap(macro["commands"][0])
            return

        def on_submit(params):
            processed_params = []
            for i, val in enumerate(params):
                prompt_name = macro["prompts"][i]
                if "[x" in prompt_name and "]" in prompt_name:
                    try:
                        mul = float(prompt_name.split("[x")[1].split("]")[0])
                        val = str(int(float(val) * mul))
                    except: pass
                processed_params.append(val)
            
            cmd = macro["commands"][0].format(*processed_params)
            self.execute_soap(cmd)

        MultiInputDialog(self, macro["name"], macro["prompts"], on_submit)

    def append_log(self, text, is_stream=True):
        if is_stream:
            self.all_logs.append(text)
            target_view = self.log_view
        else: target_view = self.console_view
        
        if is_stream:
            filter_text = self.log_filter_entry.get()
            if filter_text and not re.search(filter_text, text, re.I): return

        target_view.configure(state="normal")
        target_view.insert("end", text)
        if len(target_view.get("1.0", "end")) > 100000: target_view.delete("1.0", "2.0")
        target_view.see("end")
        target_view.configure(state="disabled")

    def clear_logs(self):
        self.all_logs = []
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        self.log_view.configure(state="disabled")

    def apply_filter(self, event=None):
        filter_text = self.log_filter_entry.get()
        self.log_view.configure(state="normal")
        self.log_view.delete("1.0", "end")
        for line in self.all_logs:
            if not filter_text or re.search(filter_text, line, re.I):
                self.log_view.insert("end", line)
        self.log_view.see("end")
        self.log_view.configure(state="disabled")

    def run_streaming_client(self):
        while True:
            try:
                self.update_status("Connecting...", "orange")
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                context = ssl.create_default_context()
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE 
                secure_sock = context.wrap_socket(sock, server_hostname=self.config["streamer_host"])
                secure_sock.connect((self.config["streamer_host"], self.config["streamer_port"]))
                secure_sock.sendall(f"{self.config['streamer_pass']}\n".encode())
                if secure_sock.recv(1024).decode().strip() == "AUTH_SUCCESS":
                    self.update_status("Connected", "green")
                    while True:
                        data = secure_sock.recv(4096).decode('utf-8', errors='ignore')
                        if not data: break
                        self.after(0, self.append_log, data)
                else: break
            except:
                self.update_status("Disconnected", "red")
                time.sleep(5)

    def update_status(self, text, color):
        self.status_label.configure(text=f"Stream: {text}", text_color=color)

    def save_server_config(self):
        self.config["streamer_host"] = self.ip_entry.get().strip()
        self.config["soap_user"] = self.user_entry.get().strip()
        self.config["soap_url"] = f"http://{self.config['streamer_host']}:7878"
        self.save_config()
        if self.pass_entry.get():
            keyring.set_password("VanguardConsole", self.config["soap_user"], self.pass_entry.get())
            self.pass_entry.delete(0, "end")
        self.append_log("Config saved.\n", False)

    def send_command(self, event=None):
        cmd = self.cmd_entry.get().strip()
        if not cmd: return
        self.command_history.append(cmd)
        self.history_index = -1
        self.cmd_entry.delete(0, "end")
        self.execute_soap(cmd)

    def execute_soap(self, command):
        password = keyring.get_password("VanguardConsole", self.config["soap_user"])
        if not password:
            self.after(0, self.append_log, f"[{datetime.now().strftime('%H:%M:%S')}] Error: Password not set.\n", False)
            return

        def task():
            soap_body = f"""<?xml version="1.0" encoding="utf-8"?>
<SOAP-ENV:Envelope xmlns:SOAP-ENV="http://schemas.xmlsoap.org/soap/envelope/" xmlns:ns1="urn:TC">
<SOAP-ENV:Body><ns1:executeCommand><command>{command}</command></ns1:executeCommand></SOAP-ENV:Body></SOAP-ENV:Envelope>"""
            try:
                response = requests.post(self.config["soap_url"], auth=(self.config["soap_user"], password), data=soap_body, timeout=10, headers={'Content-Type': 'text/xml'})
                result = response.text
                if response.status_code == 200:
                    if "<result>" in result: result = result.split("<result>")[1].split("</result>")[0]
                    self.after(0, self.append_log, f"\n> {command}\n{result}\n", False)
                else:
                    if "faultstring" in result: result = result.split("<faultstring>")[1].split("</faultstring>")[0]
                    self.after(0, self.append_log, f"\n> {command}\nError {response.status_code}: {result}\n", False)
            except Exception as e:
                self.after(0, self.append_log, f"\n> {command}\nError: {e}\n", False)
        
        threading.Thread(target=task, daemon=True).start()

    def history_up(self, event):
        if not self.command_history: return
        if self.history_index == -1: self.history_index = len(self.command_history) - 1
        elif self.history_index > 0: self.history_index -= 1
        self.cmd_entry.delete(0, "end")
        self.cmd_entry.insert(0, self.command_history[self.history_index])

    def history_down(self, event):
        if self.history_index == -1: return
        if self.history_index < len(self.command_history) - 1:
            self.history_index += 1
            self.cmd_entry.delete(0, "end")
            self.cmd_entry.insert(0, self.command_history[self.history_index])
        else:
            self.history_index = -1
            self.cmd_entry.delete(0, "end")

if __name__ == "__main__":
    app = VanguardConsole()
    app.mainloop()
