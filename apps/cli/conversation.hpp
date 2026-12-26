#pragma once
#include "communication/client/client.hpp"
namespace athena {
bool interactive_terminal();
int run_conversation(const ClientConfig &, bool no_color);
} // namespace athena
