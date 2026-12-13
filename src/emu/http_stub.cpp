// license:BSD-3-Clause
// Headless stub for http_manager when building the Retrom WASM runtime.

#include "emu.h"
#include "http.h"

namespace webpp
{
class http_server {};
class ws_server {};
struct Connection {};
}

http_manager::http_manager(bool active, short port, const char *root)
	: m_active(false)
	, m_root(root ? root : "")
{
}

http_manager::~http_manager() = default;

void http_manager::clear()
{
}

void http_manager::add_http_handler(const std::string &path, http_handler handler)
{
}

void http_manager::remove_http_handler(const std::string &path)
{
}
