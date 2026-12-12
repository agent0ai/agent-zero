import asyncio
from helpers import errors, files, plugins
from helpers.extension import Extension
from helpers.dirty_json import DirtyJson
from agent import LoopData
from helpers.log import LogItem
from helpers.defer import DeferredTask, THREAD_BACKGROUND
from langchain_core.messages import HumanMessage, SystemMessage

# Direct import - this extension lives inside the memory plugin
from plugins._memory.helpers.memory import Memory
from plugins._memory.tools.memory import DEFAULT_THRESHOLD as DEFAULT_MEMORY_THRESHOLD

class MemorizeSolutions(Extension):

    def execute(self, loop_data: LoopData = LoopData(), **kwargs):
        # try:
        if not self.agent:
            return

        set = plugins.get_plugin_config("_memory", self.agent)
        if not set:
            return None

        if not set["memory_memorize_enabled"]:
            return
 
        # show full util message
        log_item = self.agent.context.log.log(
            type="util",
            heading="Memorizing succesful solutions...",
        )

        # memorize in background
        task = DeferredTask(thread_name=THREAD_BACKGROUND)
        task.start_task(self.memorize, loop_data, log_item)
        # task = asyncio.create_task(self.memorize(loop_data, log_item))

    async def memorize(self, loop_data: LoopData, log_item: LogItem, **kwargs):
        if not self.agent:
            return

        try:

            set = plugins.get_plugin_config("_memory", self.agent)
            if not set:
                return None


            db = await Memory.get(self.agent)

            # build a native message list: optional system prompt, history, instruction last
            instruction = self.agent.read_prompt("memory.solutions_sum.sys.md")
            messages = self.agent.history.output_langchain()

            # include the main system prompt only when the utility model matches
            # the chat model, so the request prefix can reuse the provider cache
            chat_model = self.agent.get_chat_model()
            util_model = self.agent.get_utility_model()
            chat_key = chat_model.model_name
            util_key = util_model.model_name
            if chat_key and util_key and chat_key == util_key:
                system_text = files.remove_code_fences(
                    "\n\n".join(loop_data.system), language="json"
                )
                if system_text:
                    messages.insert(0, SystemMessage(content=system_text))

            messages.append(HumanMessage(content=instruction))

            # log query streamed by LLM
            # async def log_callback(content):
            #     log_item.stream(content=content)

            # call util llm to find solutions in history
            solutions_json = await self.agent.call_utility_model(
                messages=messages,
                # callback=log_callback,
                background=True,
            )

            # log query < no need for streaming utility messages
            log_item.update(content=solutions_json)



            # Add validation and error handling for solutions_json
            if not solutions_json or not isinstance(solutions_json, str):
                log_item.update(heading="No response from utility model.")
                return

            # Strip any whitespace that might cause issues
            solutions_json = solutions_json.strip()

            if not solutions_json:
                log_item.update(heading="Empty response from utility model.")
                return

            try:
                solutions = DirtyJson.parse_string(solutions_json)
            except Exception as e:
                log_item.update(heading=f"Failed to parse solutions response: {str(e)}")
                return

            # Validate that solutions is a list or convertible to one
            if solutions is None:
                log_item.update(heading="No valid solutions found in response.")
                return

            # If solutions is not a list, try to make it one
            if not isinstance(solutions, list):
                if isinstance(solutions, (str, dict)):
                    solutions = [solutions]
                else:
                    log_item.update(heading="Invalid solutions format received.")
                    return

            if not isinstance(solutions, list) or len(solutions) == 0:
                log_item.update(heading="No successful solutions to memorize.")
                return
            else:
                solutions_txt = "\n\n".join([str(solution) for solution in solutions]).strip()
                log_item.update(
                    heading=f"{len(solutions)} successful solutions to memorize.", solutions=solutions_txt
                )

            # Process solutions with intelligent consolidation
            total_processed = 0
            total_consolidated = 0
            rem = []

            for solution in solutions:
                # Convert solution to structured text
                if isinstance(solution, dict):
                    problem = solution.get('problem', 'Unknown problem')
                    solution_text = solution.get('solution', 'Unknown solution')
                    txt = f"# Problem\n {problem}\n# Solution\n {solution_text}"
                else:
                    # If solution is not a dict, convert it to string
                    txt = f"# Solution\n {str(solution)}"

                if set["memory_memorize_consolidation"]:
                    try:
                        # Use intelligent consolidation system
                        from plugins._memory.helpers.memory_consolidation import create_memory_consolidator
                        consolidator = create_memory_consolidator(
                            self.agent,
                            similarity_threshold=DEFAULT_MEMORY_THRESHOLD,  # More permissive for discovery
                            max_similar_memories=6,    # Fewer for solutions (more complex)
                            max_llm_context_memories=3
                        )

                        # Create solution-specific log for detailed tracking
                        solution_log = None # too many utility messages, skip log for now
                        # solution_log = self.agent.context.log.log(
                        #     type="util",
                        #     heading=f"Processing solution: {txt[:50]}...",
                        #     update_progress="none"  # Don't affect status bar
                        # )

                        # Process with intelligent consolidation
                        result_obj = await consolidator.process_new_memory(
                            new_memory=txt,
                            area=Memory.Area.SOLUTIONS.value,
                            metadata={"area": Memory.Area.SOLUTIONS.value},
                            log_item=solution_log
                        )

                        # Update the individual log item with completion status but keep it temporary
                        if result_obj.get("success"):
                            total_consolidated += 1
                            if solution_log:
                                solution_log.update(
                                    result="Solution processed successfully",
                                    heading=f"Solution completed: {txt[:50]}...",
                                    update_progress="none"  # Show briefly then disappear
                                )
                        else:
                            if solution_log:
                                solution_log.update(
                                    result="Solution processing failed",
                                    heading=f"Solution failed: {txt[:50]}...",
                                    update_progress="none"  # Show briefly then disappear
                                )
                        total_processed += 1

                    except Exception as e:
                        # Log error but continue processing
                        log_item.update(consolidation_error=str(e))
                        total_processed += 1

                    # Update final results with structured logging
                    log_item.update(
                        heading=f"Solution memorization completed: {total_processed} solutions processed, {total_consolidated} intelligently consolidated",
                        solutions=solutions_txt,
                        result=f"{total_processed} solutions processed, {total_consolidated} intelligently consolidated",
                        solutions_processed=total_processed,
                        solutions_consolidated=total_consolidated,
                        update_progress="none"
                    )
                else:
                    # remove previous solutions too similiar to this one
                    if set["memory_memorize_replace_threshold"] > 0:
                        rem += await db.delete_documents_by_query(
                            query=txt,
                            threshold=set["memory_memorize_replace_threshold"],
                            filter=f"area=='{Memory.Area.SOLUTIONS.value}'",
                        )
                        if rem:
                            rem_txt = "\n\n".join(Memory.format_docs_plain(rem))
                            log_item.update(replaced=rem_txt)

                    # insert new solution
                    await db.insert_text(text=txt, metadata={"area": Memory.Area.SOLUTIONS.value})

                    log_item.update(
                        result=f"{len(solutions)} solutions memorized.",
                        heading=f"{len(solutions)} solutions memorized.",
                    )
                    if rem:
                        log_item.stream(result=f"\nReplaced {len(rem)} previous solutions.")


        except Exception as e:
            err = errors.format_error(e)
            self.agent.context.log.log(
                type="warning", heading="Memorize solutions extension error", content=err
            )
