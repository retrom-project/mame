// license:BSD-3-Clause
// Headless no-op stub for MAME's interactive debugger subsystem.

#include "emu.h"
#include "debugger.h"
#include "fileio.h"
#include "debug/debugcmd.h"
#include "debug/debugcon.h"
#include "debug/debugcpu.h"
#include "debug/debugvw.h"
#include "debug/express.h"
#include "debug/points.h"
#include "debug/textbuf.h"

#include <cstdlib>

// ---- debugger_manager ----

debugger_manager::debugger_manager(running_machine &machine)
	: m_machine(machine)
{
}

debugger_manager::~debugger_manager() = default;

void debugger_manager::debug_break()
{
}

bool debugger_manager::within_instruction_hook()
{
	return false;
}

void debugger_manager::refresh_display()
{
}

void debugger_flush_all_traces_on_abnormal_exit()
{
}

// ---- debugger_cpu ----

bool debugger_cpu::comment_save()
{
	return false;
}

// ---- debug_view_manager ----

debug_view_manager::debug_view_manager(running_machine &machine)
	: m_machine(machine)
	, m_viewlist(nullptr)
{
}

debug_view_manager::~debug_view_manager() = default;

// ---- device_debug ----

device_debug::tracer::~tracer() = default;

debug_watchpoint::~debug_watchpoint() = default;

symbol_entry::~symbol_entry() = default;

device_debug::device_debug(device_t &device)
	: m_device(device)
	, m_exec(nullptr)
	, m_memory(nullptr)
	, m_state(nullptr)
	, m_disasm(nullptr)
	, m_flags(0)
	, m_stepaddr(0)
	, m_stepsleft(0)
	, m_delay_steps(0)
	, m_stopaddr(0)
	, m_stoptime(attotime::zero)
	, m_stopirq(0)
	, m_stopexception(0)
	, m_endexectime(attotime::zero)
	, m_total_cycles(0)
	, m_last_total_cycles(0)
	, m_was_waiting(false)
	, m_pc_history_index(0)
	, m_pc_history_valid(0)
	, m_triggered_breakpoint(nullptr)
	, m_triggered_watchpoint(nullptr)
	, m_track_pc(false)
	, m_comment_change(0)
	, m_track_mem(false)
{
}

device_debug::~device_debug() = default;

void device_debug::start_hook(const attotime &endtime)
{
}

void device_debug::stop_hook()
{
}

void device_debug::interrupt_hook(int irqline, offs_t pc)
{
}

void device_debug::exception_hook(int exception)
{
}

void device_debug::privilege_hook()
{
}

void device_debug::instruction_hook(offs_t curpc)
{
}

void device_debug::wait_hook()
{
}

void device_debug::go(offs_t targetpc)
{
}

// ---- text_buffer ----

void text_buffer_deleter::operator()(text_buffer *text) const
{
}

// ---- debugger_console ----

debugger_console::~debugger_console() = default;

void debugger_console::register_command(
	std::string_view command,
	u32 flags,
	int minparams,
	int maxparams,
	std::function<void (const std::vector<std::string_view> &)> &&handler)
{
}

void debugger_console::vprintf(util::format_argument_pack<char> const &args)
{
}

void debugger_console::vprintf(util::format_argument_pack<char> &&args)
{
}

bool debugger_console::validate_boolean_parameter(std::string_view param, bool &result)
{
	return false;
}

bool debugger_console::validate_number_parameter(std::string_view param, u64 &result)
{
	return false;
}

bool debugger_console::validate_number_parameter(std::string_view param, offs_t &result)
{
	return false;
}

// ---- symbol_table ----

symbol_entry &symbol_table::add(const char *name, int minparams, int maxparams, execute_func execute)
{
	std::abort();
}
