from typing import Sequence
from app.core.context import GatewayContext
from plugins.base import BasePlugin

class PipelineEngine:
    """
    Executes the plugins in sequential pipeline order across lifecycle stages.
    """
    # async def execute_request_pipeline(
    #         self , context : GatewayContext , plugins: Sequence[BasePlugin]
    # ) -> GatewayContext:
    #     for plugin in plugins:
    #         if context.is_aborted:
    #             break
    #         try:
    #             await plugin.on_request(context)
    #         except Exception as exc:
    #             await self._handle_error(plugin , context , exc)
    #             if context.is_aborted:
    #                 break

        # return context

    async def _handle_error(self , plugin : BasePlugin , context : GatewayContext , error : Exception) -> None:
        """
        Notify plugin of the errorn and allow graceful error handing
        """
        try:
            await plugin.on_error(context , error)
        except Exception:
            pass


    async def _run_stage(self , hook_name : str , context : GatewayContext , plugins: Sequence[BasePlugin] , stop_on_abort : bool = True) -> None:
        for plugin in plugins:
            if context.is_aborted and stop_on_abort:
                break
            try:
                hook = getattr(plugin , hook_name)
                await hook(context)
            except Exception as e:
                await self._handle_error(plugin , context , e)
                if stop_on_abort and context.is_aborted:
                    break


    async def run_inbound(self , context : GatewayContext , plugins: Sequence[BasePlugin]) -> GatewayContext:
        """
        Runs inbound lifecycle hooks befor the upstream call:
        on_request -> on_route -> before_upstream
        """
        hooks = ("on_request" , "on_route" , "before_upstream")
        for hook in hooks:
            if context.is_aborted :
                break
            await self._run_stage(hook, context, plugins , stop_on_abort=True)
        return context


    async def run_outbound(self , context : GatewayContext , plugins: Sequence[BasePlugin]) -> GatewayContext:
            """
            Runs outbound lifecycle hooks in reverse order:
            after_upstream (only if not aborted) -> on_response (always runs)
            """
            reversed_plugins = tuple(reversed(plugins))
            if not context.is_aborted:
                await self._run_stage("after_upstream", context, reversed_plugins , stop_on_abort=True)
            await self._run_stage("on_response", context, reversed_plugins , stop_on_abort=False)
            return context
